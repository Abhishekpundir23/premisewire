"""Local confirmation of displayed review rows against a published run.

A trusted host prepares notes with fresh access metadata. Preparing a row
never marks it as seen. Only the host may confirm a successful display.
"""

import secrets
import sqlite3
from collections.abc import Callable
from pathlib import Path

from .challenge import _pin
from .model import WireError
from .observer import _current, _digest, _Message
from .protocol import canonical, decode
from .recheck import MAX_REVIEWS, _Comparison, _display_for, _History, _name, _versioned_note
from .review_cause import explain_review, explain_reviews, verify_review_cause, verify_review_causes
from .tracked import TrackedTurnStore, _case

# One current slot per reviewer and note. Replace the ticket on publication
# change or metadata change. Keep the last confirmed display across prepares.
_DISPLAYS = """CREATE TABLE IF NOT EXISTS review_displays (
    reviewer TEXT NOT NULL,
    case_id TEXT NOT NULL REFERENCES heads(case_id),
    note_id TEXT NOT NULL,
    note TEXT NOT NULL,
    digest TEXT NOT NULL,
    ticket TEXT NOT NULL UNIQUE,
    pending TEXT NOT NULL,
    seen TEXT,
    confirmed INTEGER NOT NULL CHECK(confirmed IN (0,1)),
    PRIMARY KEY(reviewer, case_id, note_id)
)"""
_BINDING = ("opening", "baseline", "select")


def _size(items: list) -> None:
    if type(items) is not list or not 1 <= len(items) <= MAX_REVIEWS:
        raise WireError(f"expected 1 to {MAX_REVIEWS} display rows")


def _published(db: sqlite3.Connection, case_id: str) -> tuple[list, str]:
    pins = _current(db, case_id)
    if not pins:
        raise WireError("expected a published observer history")
    for i, pin in enumerate(pins):
        if pin is not None:
            _pin(pin)
        if pin == (pins[i - 1] if i else None):
            raise WireError("invalid published observer history")
    return pins, _digest(case_id, pins)


def _slot(db: sqlite3.Connection, reviewer: str, case_id: str, key: str):
    return db.execute(
        "SELECT * FROM review_displays WHERE reviewer=? AND case_id=? AND note_id=?",
        (reviewer, case_id, key),
    ).fetchone()


def _stored(row: sqlite3.Row) -> tuple[dict, _Comparison | dict]:
    note, request = _versioned_note(row["case_id"], decode(row["note"]))
    if (
        note["id"] != row["note_id"]
        or canonical(note) != row["note"]
        or row["confirmed"] not in (0, 1)
        or (row["confirmed"] and row["seen"] != row["pending"])
    ):
        raise WireError("inconsistent stored display record")
    _pin(row["ticket"])
    _pin(row["digest"])
    return note, request


def _previous(row: sqlite3.Row | None, note: dict) -> dict | None:
    if row is None:
        return None
    prior, _ = _stored(row)
    if note["version"] < prior["version"] or (
        note["version"] == prior["version"] and note != prior
    ):
        raise WireError("stale or conflicting display note version")
    if prior["instance"] != note["instance"]:
        return None
    if any(prior[key] != note[key] for key in _BINDING):
        raise WireError("a replaced note needs a new instance ID")
    return decode(row["seen"]) if row["seen"] is not None else None


def _save(db, row, reviewer, case_id, note, digest, checkpoint, seen):
    text = canonical(note)
    pending = canonical(checkpoint)
    if row and row["note"] == text and row["digest"] == digest:
        if row["pending"] != pending:
            raise WireError("conflicting checkpoint for the same display")
        return row["ticket"]
    ticket = secrets.token_hex(32)
    db.execute(
        """INSERT INTO review_displays(reviewer,case_id,note_id,note,digest,ticket,pending,seen,confirmed)
           VALUES (?,?,?,?,?,?,?,?,0)
           ON CONFLICT(reviewer,case_id,note_id) DO UPDATE SET
             note=excluded.note, digest=excluded.digest, ticket=excluded.ticket,
             pending=excluded.pending, seen=excluded.seen, confirmed=0""",
        (
            reviewer,
            case_id,
            note["id"],
            text,
            digest,
            ticket,
            pending,
            canonical(seen) if seen is not None else None,
        ),
    )
    return ticket


def _tickets(pending: list[dict]) -> dict[tuple[str, str], str]:
    _size(pending)
    tickets = {}
    for item in pending:
        if type(item) is not dict or set(item) != {"reviewer", "id", "ticket"}:
            raise WireError("expected a reviewer, pending note ID and ticket")
        key = _name(item["reviewer"]), _name(item["id"])
        if key in tickets:
            raise WireError("duplicate reviewer and note ID")
        tickets[key] = _pin(item["ticket"])
    return tickets


def _pending_snapshot(
    db: sqlite3.Connection, case_id: str, expected: str, tickets: dict[tuple[str, str], str]
) -> list[dict]:
    """Check the pinned ticket set inside the caller's authority transaction."""
    pins, digest = _published(db, case_id)
    if digest != expected:
        raise WireError("expected the current published history")
    reviews = []
    for (reviewer, key), ticket in tickets.items():
        row = _slot(db, reviewer, case_id, key)
        if row is None or row["confirmed"] or row["ticket"] != ticket or row["digest"] != digest:
            raise WireError("expected a current unconfirmed ticket")
        note, request = _stored(row)
        display = _display_for(note, None)
        position = (len(pins), digest) if isinstance(request, _Comparison) else (None, None)
        if canonical(display.checkpoint(*position)) != row["pending"]:
            raise WireError("invalid pending display checkpoint")
        previous = decode(row["seen"]) if row["seen"] is not None else None
        reviews.append(dict(reviewer=reviewer, note=dict(note, seen=previous)))
    return reviews


class ReviewDesk:
    """One trusted local host sharing an existing v2 RunObserver store.

    The host authenticates reviewers and publishes each permission change
    with a newer note version. Tickets are only valid at the current head.
    """

    def __init__(self, path: str | Path):
        self._store = TrackedTurnStore(path)

    def prepare(
        self, feed: _Message, *, reviewer: str, case_id: str, expected: str, notes: list[dict]
    ) -> list[dict]:
        """Prepare rows and their tickets. Never advance the confirmed display here."""
        return self._prepare(
            lambda: feed, reviewer=reviewer, case_id=case_id, expected=expected, notes=notes
        )

    def _prepare(
        self,
        load: Callable[[], _Message],
        *,
        reviewer: str,
        case_id: str,
        expected: str,
        notes: list[dict],
    ) -> list[dict]:
        _name(reviewer)
        _case(case_id)
        _pin(expected)
        _size(notes)
        requests = {}
        for original in notes:
            note, request = _versioned_note(case_id, original)
            key = note["id"]
            if key in requests:
                raise WireError("duplicate display note ID")
            requests[key] = (note, request)

        # No external I/O or feed verification under a SQLite writer lock.
        eligible = any(isinstance(request, _Comparison) for _, request in requests.values())
        history = None
        if eligible:
            # Reject a known withdrawal or stale worker before opening a file.
            # Recheck under the commit lock in case access changed while reading.
            with self._store._transaction() as db:
                if _published(db, case_id)[1] != expected:
                    raise WireError("display requires the current published history")
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_displays'"
                ).fetchone():
                    for key, (note, _) in requests.items():
                        _previous(_slot(db, reviewer, case_id, key), note)
            history = _History(load(), case_id, expected)
        results = []
        with self._store._transaction() as db:
            pins, digest = _published(db, case_id)
            if digest != expected or (history is not None and history.pins != pins):
                raise WireError("display requires the current published history")
            db.execute(_DISPLAYS)
            for key, (note, request) in requests.items():
                row = _slot(db, reviewer, case_id, key)
                previous = _previous(row, note)
                display = _display_for(note, previous)
                if isinstance(request, _Comparison):
                    decision = history.compare(request, display)
                else:
                    decision = display.result(request, display.checkpoint(None, None), False)
                ticket = _save(
                    db, row, reviewer, case_id, note, digest, decision.pop("checkpoint"), previous
                )
                results.append(dict(id=key, **decision, ticket=ticket))
        return results

    def _using_pending_many(
        self,
        operation: Callable[[list[dict]], list[dict]],
        *,
        case_id: str,
        expected: str,
        pending: list[dict],
    ) -> list[dict]:
        """Read all pending rows together on both sides of the unlocked verification."""
        _case(case_id)
        _pin(expected)
        tickets = _tickets(pending)

        def snapshot():
            with self._store._transaction(read_only=True) as db:
                return _pending_snapshot(db, case_id, expected, tickets)

        reviews = snapshot()
        result = operation(reviews)
        if snapshot() != reviews:
            raise WireError("display changed while explaining the review")
        return result

    def _using_pending(
        self,
        operation: Callable[[dict], dict],
        *,
        case_id: str,
        reviewer: str,
        expected: str,
        pending: dict,
    ) -> dict:
        if type(pending) is not dict or set(pending) != {"id", "ticket"}:
            raise WireError("expected a pending note ID and ticket")
        return self._using_pending_many(
            lambda reviews: [operation(reviews[0]["note"])],
            case_id=case_id,
            expected=expected,
            pending=[dict(pending, reviewer=reviewer)],
        )[0]

    def explain_pending_reviews(
        self, feed: _Message, *, case_id: str, expected: str, pending: list[dict]
    ) -> list[dict]:
        """Explain a host queue of pending reviewer, ID and ticket triples without saving it."""
        host = dict(case_id=case_id, expected=expected)
        return self._using_pending_many(
            lambda reviews: explain_reviews(feed, **host, reviews=reviews), **host, pending=pending
        )

    def verify_pending_causes(
        self,
        packets: str | bytes,
        feed: _Message,
        *,
        case_id: str,
        expected: str,
        pending: list[dict],
    ) -> list[dict]:
        """Verify the whole queue and return nothing if a ticket changed during the read."""
        host = dict(case_id=case_id, expected=expected)
        return self._using_pending_many(
            lambda reviews: verify_review_causes(packets, feed, **host, reviews=reviews),
            **host,
            pending=pending,
        )

    def explain_pending(
        self, feed: _Message, *, case_id: str, reviewer: str, expected: str, pending: dict
    ) -> dict:
        """Explain a prepared ticket without exposing or changing its private checkpoint."""
        host = dict(case_id=case_id, reviewer=reviewer, expected=expected)
        return self._using_pending(
            lambda note: explain_review(feed, **host, note=note), **host, pending=pending
        )

    def verify_pending_cause(
        self,
        packet: str | bytes,
        feed: _Message,
        *,
        case_id: str,
        reviewer: str,
        expected: str,
        pending: dict,
    ) -> dict:
        """Recheck a handoff while its trusted local ticket remains pending."""
        host = dict(case_id=case_id, reviewer=reviewer, expected=expected)
        return self._using_pending(
            lambda note: verify_review_cause(packet, feed, **host, note=note),
            **host,
            pending=pending,
        )

    def confirm(self, *, reviewer: str, case_id: str, shown: list[dict]) -> list[dict]:
        """Commit only the displayed subset. A single invalid row aborts the whole call."""
        _name(reviewer)
        _case(case_id)
        _size(shown)
        tickets = {}
        for entry in shown:
            if type(entry) is not dict or set(entry) != {"id", "ticket"}:
                raise WireError("expected the displayed note ID and ticket")
            key = _name(entry["id"])
            if key in tickets:
                raise WireError("duplicate displayed note ID")
            tickets[key] = _pin(entry["ticket"])

        results = []
        with self._store._transaction() as db:
            pins, digest = _published(db, case_id)
            for key, ticket in tickets.items():
                row = _slot(db, reviewer, case_id, key)
                if row is None or row["ticket"] != ticket or row["digest"] != digest:
                    raise WireError("unknown or stale display ticket")
                note, request = _stored(row)
                display = _display_for(note, None)
                if isinstance(request, _Comparison):
                    rev = request.revision
                    if (
                        rev > len(pins)
                        or pins[rev - 1] != request.original
                        or _digest(case_id, pins[:rev]) != request.prefix
                        or request.baseline not in pins[:rev]
                    ):
                        raise WireError("stored note conflicts with the published history")
                    checkpoint = display.checkpoint(len(pins), digest)
                else:
                    checkpoint = display.checkpoint(None, None)
                if canonical(checkpoint) != row["pending"]:
                    raise WireError("invalid pending display checkpoint")
                outcome = "duplicate"
                if not row["confirmed"]:
                    change = db.execute(
                        """UPDATE review_displays SET seen=pending, confirmed=1
                           WHERE reviewer=? AND case_id=? AND note_id=? AND ticket=? AND confirmed=0""",
                        (reviewer, case_id, key, ticket),
                    )
                    if change.rowcount != 1:
                        raise WireError("display changed before confirmation")
                    outcome = "saved"
                results.append(dict(id=key, outcome=outcome))
        return results
