"""A local, durable review queue for one or more approved release histories."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from .decision_table import Loader, _binding, _snapshot
from .model import WireError
from .observer import MAX_SAMPLES, _message
from .observer import _digest as _feed_digest
from .policy_queue import Authority, Feed, _digest
from .protocol import canonical, decode
from .review_interval import _CURRENT, _continuous, review_interval
from .rollout import Stamp, _decision, _hash, _notes
from .scope import GRANTS
from .tracked import _case, _revision

MAX_CATCH_UP = 32
_HISTORY_FIELDS = {"epoch", "revision", "expected", "table", "previous"}
_APPLICATION = 0x50574C31  # PWL1
_SCOPE = b"premisewire/review-subscriptions/1\n"
_STATE = b"premisewire/review-ledger/1\n"
_TICKET = b"premisewire/review-ack/1\n"
_SCHEMA = """CREATE TABLE review_ledgers (
    reviewer TEXT NOT NULL,
    case_id TEXT NOT NULL,
    body TEXT NOT NULL,
    checksum TEXT NOT NULL,
    PRIMARY KEY (reviewer, case_id)
) WITHOUT ROWID"""


class _Review(NamedTuple):
    approval: dict
    notes: list
    previous: str | None
    revision: int | None = None


class _Decision(NamedTuple):
    review: _Review
    revision: int
    answers: dict
    stamp: str


def _approval(record):
    if (
        type(record) is not dict
        or type(record.get("grant")) is not str
        or record["grant"] not in GRANTS
    ):
        raise WireError("expected a current ledger grant")
    if record["grant"] != "both":
        return None
    if record.keys() != {"grant", "approval", "notes", "previous"}:
        raise WireError("expected a table approval, notes and previous stamp")
    current = _snapshot(record["approval"])
    if current is None:
        raise WireError("expected a complete table approval")
    previous = record["previous"]
    if previous is not None:
        previous = _digest(previous)
    return _Review(current, _notes(record["notes"], current["table"]["goals"]), previous)


def _schedule(record, catch_up):
    """Snapshot the live grant once. Historical entries contain no grants."""
    if not catch_up or type(record) is not dict or record.get("grant") != "both":
        single = _approval(record)
        return None if single is None else [single]

    host = record.copy()
    history = host.pop("history", None)
    if type(history) is not list or not 1 <= len(history) < MAX_CATCH_UP:
        raise WireError("expected 1–31 missed decisions before the current decision")
    final = _approval(host)
    latest = final.approval
    if final.previous is None:
        raise WireError("catch-up requires a previous stamp")

    schedule = []
    earliest = latest["opening"]["revision"]
    epoch = 0
    for row in history:
        if type(row) is not dict or row.keys() != _HISTORY_FIELDS:
            raise WireError("expected historical decision metadata")
        revision = _revision(row["revision"])
        number = _revision(row["epoch"])
        binding = _binding(row["table"])
        if not epoch < number < latest["epoch"] or not earliest <= revision <= MAX_SAMPLES:
            raise WireError("out-of-order decision history")
        if binding["goals"] != latest["table"]["goals"]:
            raise WireError("historical questions differ from the current review")
        # Authority for every read comes from the current host. Only evidence,
        # epoch and policy may vary within the approved window.
        step = dict(latest, epoch=number, expected=_digest(row["expected"]), table=binding)
        schedule.append(_Review(step, final.notes, _digest(row["previous"]), revision))
        epoch, earliest = number, revision
    schedule.append(final)
    return schedule


def _interval(target, approval):
    return review_interval(
        target,
        case_id=approval["case_id"],
        expected=approval["expected"],
        opening=approval["opening"],
        grant="both",
    )


def _prefix_digest(case, samples):
    # The full interval check has already rebuilt each capture and verified
    # its fingerprint. Outages retain their position in the digest.
    return _feed_digest(case, [None if row is None else row["fingerprint"] for row in samples])


def _prefix_interval(end, samples, length):
    """Project a prefix of the already verified feed, never an unchecked feed."""
    offset = end["offset"]
    if not offset <= length <= end["revision"]:
        raise WireError("historical revision outside the approved interval")
    prefix = samples[:length]
    last = prefix[-1]
    current = citation = "unknown"
    if last is not None:
        current = _CURRENT[last["status"]]
        same = canonical(prefix[offset - 1]["receipt"]) == canonical(last["receipt"])
        citation = "yes" if same else "no"
    return dict(
        end,
        revision=length,
        digest=_prefix_digest(end["case"], prefix),
        continuous=_continuous(prefix, offset),
        current=current,
        citation=citation,
    )


def _verify(schedule, target, load_table, load_stamps, current):
    # Verify the complete current feed before taking any historical prefix.
    latest = schedule[-1].approval
    end = _interval(target, latest)
    size = end["revision"]
    intervals = {size: end}
    decisions = []
    stamps = bytearray()
    for review in schedule:
        approval = review.approval
        if decisions and review.previous != decisions[-1].stamp:
            raise WireError("broken predecessor link in decision history")
        length = size if review.revision is None else review.revision
        if length not in intervals:
            intervals[length] = _prefix_interval(end, target["samples"], length)
        interval = intervals[length]
        if interval["digest"] != approval["expected"]:
            raise WireError("historical digest does not match evidence revision")

        table = load_table(approval["table"]["artifact"])
        if not current():
            return None
        _, answers, stamp = _decision(approval, interval, table)
        decisions.append(_Decision(review, length, answers, stamp.hex()))
        stamps.extend(stamp)

    saved = load_stamps()
    if not current():
        return None
    if type(saved) is not bytes or saved != bytes(stamps):
        raise WireError("table delivery differs")
    return decisions


def _begin(db, enroll, read_only):
    db.execute("PRAGMA synchronous=FULL")
    db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if enroll and app == version == 0 and not db.execute("SELECT 1 FROM sqlite_master").fetchone():
        db.execute(f"PRAGMA application_id={_APPLICATION}")
        db.execute("PRAGMA user_version=1")
        db.execute(_SCHEMA)
    elif app != _APPLICATION or version != 1:
        raise WireError("expected a PremiseWire review ledger v1")


def _commit(db):
    db.commit()


def _read(db, key):
    row = db.execute(
        "SELECT body, checksum FROM review_ledgers WHERE reviewer=? AND case_id=?", key
    ).fetchone()
    if row is None:
        return None
    raw, checksum = row
    if type(raw) is not str:
        raise WireError("invalid ledger state")
    state = decode(raw)
    if type(state) is not dict or canonical(state) != raw or _hash(_STATE, state).hex() != checksum:
        raise WireError("inconsistent ledger state")
    return state


def _write(db, key, state):
    db.execute(
        """INSERT INTO review_ledgers(reviewer, case_id, body, checksum) VALUES(?,?,?,?)
        ON CONFLICT(reviewer, case_id) DO UPDATE SET body=excluded.body, checksum=excluded.checksum""",
        (*key, canonical(state), _hash(_STATE, state).hex()),
    )


def _record_changes(state, notes, answers, epoch):
    for note in notes:
        changed = [g for g in note["goals"] if state["answers"][g] != answers[g]]
        if not changed:
            continue
        # Retain every affected goal until acknowledged, including a reversal
        # back to the original answer. Each goal has at most four distinct states.
        entry = state["pending"].setdefault(
            note["id"], dict(first_epoch=epoch, updates=0, goals={})
        )
        entry["last_epoch"] = epoch
        entry["updates"] += 1
        for goal in changed:
            change = entry["goals"].setdefault(
                goal, dict(baseline=state["answers"][goal], observed=[])
            )
            if answers[goal] not in change["observed"]:
                change["observed"].append(answers[goal])


def _pending(state, notes):
    rows = []
    for note in notes:
        name = note["id"]
        entry = state["pending"].get(name)
        if entry is None:
            continue
        changes = [
            dict(goal=g, current=state["answers"][g], **entry["goals"][g])
            for g in note["goals"]
            if g in entry["goals"]
        ]
        row = dict(
            id=name,
            first_epoch=entry["first_epoch"],
            last_epoch=entry["last_epoch"],
            updates=entry["updates"],
            changes=changes,
        )
        row["ticket"] = _hash(
            _TICKET, [state["scope"], state["stamp"], state["previous"], row]
        ).hex()
        rows.append(row)
    return rows


def _ack(state, notes, note_id, ticket):
    _case(note_id)
    _digest(ticket)
    if state["confirmed"].get(note_id) == ticket:
        return "duplicate"
    if not any(row["id"] == note_id and row["ticket"] == ticket for row in _pending(state, notes)):
        raise WireError("stale or mismatched review acknowledgment")
    del state["pending"][note_id]
    state["confirmed"][note_id] = ticket
    return "acknowledged"


def _apply(state, decisions, target, operation, ack):
    """Join the verified window to the durable head inside the write transaction."""
    first, final = decisions[0], decisions[-1]
    approval, notes, previous, _ = final.review
    case = approval["case_id"]
    scope = _hash(
        _SCOPE, [case, approval["reviewer"], approval["opening"], approval["table"]["goals"], notes]
    ).hex()
    if state is None:
        if operation != "enroll":
            raise WireError("no enrolled baseline for this review")
        state = dict(scope=scope, pending={})
        action = "enrolled"
    elif state["scope"] != scope:
        raise WireError("review scope differs from the enrolled baseline")
    elif state["stamp"] == final.stamp:
        if previous != state["previous"]:
            raise WireError("incorrect predecessor for this review")
        if operation == "acknowledge":
            return state, _ack(state, notes, *ack)
        # A retry must preserve acknowledgments made since the first delivery.
        return state, "pending" if operation == "pending" else "duplicate"
    else:
        if (
            operation not in ("advance", "catch-up")
            or first.review.previous != state["stamp"]
            or first.review.approval["epoch"] <= state["epoch"]
        ):
            raise WireError("stale or out-of-order review")
        size = state["revision"]
        if size > first.revision:
            raise WireError("review history was shortened")
        # The interval check rebuilt every capture and verified its fingerprint.
        # Reuse those fingerprints to compare the enrolled prefix under the lock.
        if state["expected"] != first.review.approval["expected"]:
            if _prefix_digest(case, target["samples"][:size]) != state["expected"]:
                raise WireError("review history diverged from the enrolled prefix")
        action = "advanced"

    # Apply against the latest acknowledgments, including those that arrived
    # during verification. Never save or return an intermediate queue.
    for step in decisions:
        selected = {g: step.answers[g] for note in notes for g in note["goals"]}
        if action == "advanced":
            _record_changes(state, notes, selected, step.review.approval["epoch"])
        state["answers"] = selected
    state.update(
        stamp=final.stamp,
        previous=previous,
        epoch=approval["epoch"],
        expected=approval["expected"],
        revision=final.revision,
        confirmed={},
    )
    return state, action


class ReviewLedger:
    """One SQLite file in a host-controlled directory. Each operation rechecks its inputs."""

    def __init__(self, path: str | Path):
        if not str(path) or str(path) == ":memory:":
            raise WireError("use a persistent review ledger file")
        self._uri = Path(path).absolute().as_uri()

    def enroll(self, authority: Authority, load_feed: Feed, load_table: Loader, load_stamp: Stamp):
        """Record an explicitly accepted baseline, without replacing an existing one."""
        return self._run("enroll", authority, load_feed, load_table, load_stamp)

    def advance(self, authority: Authority, load_feed: Feed, load_table: Loader, load_stamp: Stamp):
        """Apply one ordered successor or recognize a retry of the current one."""
        return self._run("advance", authority, load_feed, load_table, load_stamp)

    def catch_up(
        self, authority: Authority, load_feed: Feed, load_table: Loader, load_stamps: Stamp
    ):
        """Check missed decisions and the current receipt, then save only the final queue."""
        return self._run("catch-up", authority, load_feed, load_table, load_stamps)

    def pending(self, authority: Authority, load_feed: Feed, load_table: Loader, load_stamp: Stamp):
        """Reconstruct the current decision before disclosing pending changes."""
        return self._run("pending", authority, load_feed, load_table, load_stamp)

    def acknowledge(
        self,
        note_id: str,
        ticket: str,
        authority: Authority,
        load_feed: Feed,
        load_table: Loader,
        load_stamp: Stamp,
    ):
        """Record a human acknowledgment for exactly one currently displayed note."""
        return self._run(
            "acknowledge", authority, load_feed, load_table, load_stamp, (note_id, ticket)
        )

    def _run(self, operation, authority, load_feed, load_table, load_stamp, ack=None):
        denied = {"action": "deny"}
        catch_up = operation == "catch-up"
        schedule = _schedule(authority(), catch_up)
        if schedule is None:
            return denied
        approval, notes, previous, _ = schedule[-1]

        def current():
            return schedule == _schedule(authority(), catch_up)

        if operation == "enroll" and previous is not None:
            raise WireError("enrollment requires a new baseline")
        if operation == "advance" and previous is None:
            raise WireError("advancing requires a previous stamp")
        feed = load_feed()
        if not current():
            return denied
        target = _message(feed)
        decisions = _verify(schedule, target, load_table, load_stamp, current)
        if decisions is None:
            return denied
        case = approval["case_id"]
        key = approval["reviewer"], case
        read_only = operation == "pending"
        mode = "ro" if read_only else "rwc" if operation == "enroll" else "rw"
        try:
            with closing(sqlite3.connect(self._uri + "?mode=" + mode, uri=True, timeout=5)) as db:
                _begin(db, operation == "enroll", read_only)
                if not current():
                    return denied
                state, action = _apply(_read(db, key), decisions, target, operation, ack)
                if action not in ("pending", "duplicate"):
                    _write(db, key, state)
                report = dict(
                    action=action,
                    case=case,
                    reviewer=key[0],
                    epoch=approval["epoch"],
                    pending=_pending(state, notes),
                )
                if not current():
                    return denied
                _commit(db)
        except sqlite3.Error as error:
            raise WireError("review ledger unavailable") from error
        return report if current() else denied
