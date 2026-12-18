"""One local review arrival per request, serialized with the review authority.

The host authenticates the reviewer and owns the request ID, selection and
pins. An arrival is a durable inbox entry. It never implies a display.
"""

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .challenge import _pin
from .model import WireError
from .protocol import _hash, canonical, decode
from .recheck import MAX_REVIEWS, _name
from .review_checkpoint import _resume
from .review_desk import _pending_snapshot, _published, _tickets
from .review_refs import _selection
from .tracked import TrackedTurnStore, _case

_SCHEMA = """CREATE TABLE IF NOT EXISTS review_deliveries (
    request TEXT PRIMARY KEY NOT NULL,
    case_id TEXT NOT NULL REFERENCES heads(case_id),
    reviewer TEXT NOT NULL,
    expected TEXT NOT NULL,
    digest TEXT NOT NULL,
    slots TEXT NOT NULL,
    binding TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','accepted','acknowledged','cancelled'))
)"""
_SELECT = "SELECT request,expected,digest,slots,binding,state FROM review_deliveries"
_ARRIVED = ("accepted", "acknowledged")
_UNAVAILABLE = "Review delivery unavailable."


@dataclass(frozen=True)
class _Entry:
    request: str
    case: str
    reviewer: str
    expected: str
    digest: str
    slots: list[dict]
    state: str

    @property
    def binding(self) -> str:
        return _hash(
            [
                "premisewire/review-delivery/1",
                self.request,
                self.case,
                self.reviewer,
                self.expected,
                self.digest,
                self.slots,
            ]
        )

    def status(self) -> dict:
        return dict(request=self.request, state=self.state, id=self.binding)

    def receipt(self) -> dict:
        if self.state not in _ARRIVED:
            raise WireError(_UNAVAILABLE)
        return dict(format="premisewire/review-arrival/1", request=self.request, id=self.binding)


def _entry(request, case, reviewer, expected, digest, slots, state) -> _Entry:
    pairs = _selection(slots)
    if len({key for key, _ in pairs}) > MAX_REVIEWS:
        raise WireError("too many distinct notes")
    if state not in ("pending", "cancelled", *_ARRIVED):
        raise WireError(_UNAVAILABLE)
    return _Entry(
        _name(request),
        _case(case),
        _name(reviewer),
        _pin(expected),
        _pin(digest),
        [dict(id=k, field=f) for k, f in pairs],
        state,
    )


def _exists(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_deliveries'"
        ).fetchone()
        is not None
    )


def _set(db: sqlite3.Connection, entry: _Entry, state: str) -> dict:
    changed = db.execute(
        "UPDATE review_deliveries SET state=? WHERE request=? AND binding=? AND state=?",
        (state, entry.request, entry.binding, entry.state),
    )
    if changed.rowcount != 1:
        raise WireError(_UNAVAILABLE)
    return dict(entry.status(), state=state)


class ReviewDelivery:
    """Private coordinator and recipient sharing a single trusted v2 review store."""

    def __init__(self, database: str | Path, *, case_id: str, reviewer: str):
        self._store = TrackedTurnStore(database)
        self._case = _case(case_id)
        self._reviewer = _name(reviewer)

    def _load(self, db, request: str) -> _Entry:
        _name(request)
        if not _exists(db):
            raise WireError(_UNAVAILABLE)
        row = db.execute(
            _SELECT + " WHERE request=? AND case_id=? AND reviewer=?",
            (request, self._case, self._reviewer),
        ).fetchone()
        if row is None:
            raise WireError(_UNAVAILABLE)
        return self._stored(row)

    def _stored(self, row: sqlite3.Row) -> _Entry:
        if type(row["slots"]) is not str:
            raise WireError(_UNAVAILABLE)
        entry = _entry(
            row["request"],
            self._case,
            self._reviewer,
            row["expected"],
            row["digest"],
            decode(row["slots"]),
            row["state"],
        )
        if canonical(entry.slots) != row["slots"] or entry.binding != row["binding"]:
            raise WireError(_UNAVAILABLE)
        return entry

    def _get(self, request: str) -> _Entry:
        with self._store._transaction(read_only=True) as db:
            return self._load(db, request)

    def enqueue(self, request: str, *, slots: list[dict], expected: str, digest: str) -> dict:
        """Register immutable host intent. Reuse the same request only for exact retries."""
        entry = _entry(request, self._case, self._reviewer, expected, digest, slots, "pending")
        with self._store._transaction() as db:
            db.execute(_SCHEMA)
            db.execute(
                "CREATE INDEX IF NOT EXISTS review_routes ON review_deliveries(case_id,reviewer,request)"
            )
            if db.execute("SELECT 1 FROM review_deliveries WHERE request=?", (request,)).fetchone():
                old = self._load(db, request)
                if old.binding != entry.binding:
                    raise WireError("conflicting review delivery request")
                return old.status()
            if _published(db, self._case)[1] != expected:
                raise WireError(_UNAVAILABLE)
            db.execute(
                """INSERT INTO review_deliveries
                   (request,case_id,reviewer,expected,digest,slots,binding,state)
                   VALUES (?,?,?,?,?,?,?,'pending')""",
                (
                    request,
                    self._case,
                    self._reviewer,
                    expected,
                    digest,
                    canonical(entry.slots),
                    entry.binding,
                ),
            )
            return entry.status()

    def status(self, request: str) -> dict:
        return self._get(request).status()

    def receipt(self, request: str) -> dict:
        """Historical acknowledgement, with no access to the checkpoint or its answers."""
        return self._get(request).receipt()

    def _list(self, states, after, limit) -> list[dict]:
        if after is not None:
            _name(after)
        if type(limit) is not int or not 1 <= limit <= 256:
            raise WireError("expected a page size between 1 and 256")
        with self._store._transaction(read_only=True) as db:
            if not _exists(db):
                return []
            rows = db.execute(
                _SELECT
                + """ WHERE case_id=? AND reviewer=? AND state IN (?,?) AND request>?
                   ORDER BY request LIMIT ?""",
                (self._case, self._reviewer, *states, after or "", limit),
            )
            return [self._stored(row).status() for row in rows]

    def outbox(self, *, after: str | None = None, limit: int = 64) -> list[dict]:
        """Pending work and arrivals whose acknowledgements may have been lost."""
        return self._list(("pending", "accepted"), after, limit)

    def arrivals(self, *, after: str | None = None, limit: int = 64) -> list[dict]:
        """Local inbox history. Check each entry at read time."""
        return self._list(_ARRIVED, after, limit)

    def _resolve(self, entry, checkpoint, feed, pending, packets):
        return _resume(
            checkpoint,
            entry.digest,
            entry.slots,
            case_id=self._case,
            reviewer=self._reviewer,
            expected=entry.expected,
            database=self._store._path,
            feed=feed,
            pending=pending,
            packets=packets,
        )

    def deliver(self, request: str, *, checkpoint, feed, pending, packets) -> dict:
        """Record the first verified arrival or recover an earlier receipt without redelivery."""
        entry = self._get(request)
        if entry.state != "pending":
            return entry.receipt()
        # Never hold the writer lock while reading external files. The current
        # publisher and any grant changes serialize with the final check below.
        try:
            _, checked = self._resolve(entry, checkpoint, feed, pending, packets)
        except WireError:
            # A concurrent worker may have committed before the evidence changed.
            # Recover only that receipt. Never serve cells on this path.
            current = self._get(request)
            if current.binding == entry.binding and current.state in _ARRIVED:
                return current.receipt()
            raise
        tickets = _tickets(checked)
        with self._store._transaction() as db:
            current = self._load(db, request)
            if entry.binding != current.binding:
                raise WireError(_UNAVAILABLE)
            if current.state != "pending":
                return current.receipt()
            _pending_snapshot(db, self._case, entry.expected, tickets)
            _set(db, entry, "accepted")
            return self._load(db, request).receipt()

    def read(self, request: str, *, checkpoint, feed, pending, packets) -> list[dict]:
        """Resolve an arrival under current access. Do not confirm it as seen."""
        entry = self._get(request)
        receipt = entry.receipt()
        cells, checked = self._resolve(entry, checkpoint, feed, pending, packets)
        with self._store._transaction(read_only=True) as db:
            if self._load(db, request).receipt() != receipt:
                raise WireError(_UNAVAILABLE)
            _pending_snapshot(db, self._case, entry.expected, _tickets(checked))
        return cells

    def acknowledge(self, request: str, receipt: dict) -> dict:
        """Close the sender's obligation only against an actual local arrival."""
        with self._store._transaction() as db:
            entry = self._load(db, request)
            if (
                type(receipt) is not dict
                or any(type(k) is not str or type(v) is not str for k, v in receipt.items())
                or receipt != entry.receipt()
            ):
                raise WireError(_UNAVAILABLE)
            if entry.state == "acknowledged":
                return entry.status()
            return _set(db, entry, "acknowledged")

    def cancel(self, request: str) -> dict:
        """Retire only an undelivered request, racing atomically with first acceptance."""
        with self._store._transaction() as db:
            entry = self._load(db, request)
            if entry.state in _ARRIVED:
                raise WireError(_UNAVAILABLE)
            if entry.state == "cancelled":
                return entry.status()
            return _set(db, entry, "cancelled")
