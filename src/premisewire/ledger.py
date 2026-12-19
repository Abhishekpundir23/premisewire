"""A local, durable review queue for one or more approved release histories."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .decision_table import Loader, _snapshot
from .model import WireError
from .observer import _message
from .policy_queue import Authority, Feed, _digest
from .protocol import canonical, decode
from .review_interval import review_interval
from .rollout import Stamp, _decision, _hash, _notes
from .scope import GRANTS
from .tracked import _case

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
    return current, _notes(record["notes"], current["table"]["goals"]), previous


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


def _transition(state, initial, target, answers, stamp, operation, ack):
    approval, notes, previous = initial
    case = approval["case_id"]
    opening = approval["opening"]
    epoch = approval["epoch"]
    scope = _hash(
        _SCOPE, [case, approval["reviewer"], opening, approval["table"]["goals"], notes]
    ).hex()
    # Save only answers to subscribed questions. Never persist the job feed or rules.
    selected = {g: answers[g] for note in notes for g in note["goals"]}
    if state is None:
        if operation != "enroll" or previous is not None:
            raise WireError("no enrolled baseline for this review")
        state = dict(scope=scope, pending={})
        action = "enrolled"
    elif state["scope"] != scope:
        raise WireError("review scope differs from the enrolled baseline")
    elif state["stamp"] == stamp:
        if previous != state["previous"]:
            raise WireError("incorrect predecessor for this review")
        if operation == "acknowledge":
            return state, _ack(state, notes, *ack)
        return state, "pending" if operation == "pending" else "duplicate"
    else:
        if operation != "advance" or previous != state["stamp"] or epoch <= state["epoch"]:
            raise WireError("stale or out-of-order review")
        size = state["revision"]
        if size > len(target["samples"]):
            raise WireError("review history was shortened")
        if state["expected"] != target["digest"]:
            prefix = dict(target, samples=target["samples"][:size], digest=state["expected"])
            review_interval(
                prefix, case_id=case, expected=state["expected"], opening=opening, grant="both"
            )
        _record_changes(state, notes, selected, epoch)
        action = "advanced"
    state.update(
        stamp=stamp,
        previous=previous,
        epoch=epoch,
        expected=target["digest"],
        revision=len(target["samples"]),
        answers=selected,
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
        initial = _approval(authority())
        if initial is None:
            return denied
        approval, notes, previous = initial

        def current():
            return initial == _approval(authority())

        if operation == "enroll" and previous is not None:
            raise WireError("enrollment requires a new baseline")
        if operation == "advance" and previous is None:
            raise WireError("advancing requires a previous stamp")
        feed = load_feed()
        if not current():
            return denied
        target = _message(feed)
        case = approval["case_id"]
        interval = review_interval(
            target,
            case_id=case,
            expected=approval["expected"],
            opening=approval["opening"],
            grant="both",
        )
        table = load_table(approval["table"]["artifact"])
        if not current():
            return denied
        _, answers, stamp = _decision(approval, interval, table)
        saved = load_stamp()
        if not current():
            return denied
        if type(saved) is not bytes or saved != stamp:
            raise WireError("table delivery differs")

        key = approval["reviewer"], case
        read_only = operation == "pending"
        mode = "ro" if read_only else "rwc" if operation == "enroll" else "rw"
        try:
            with closing(sqlite3.connect(self._uri + "?mode=" + mode, uri=True, timeout=5)) as db:
                _begin(db, operation == "enroll", read_only)
                if not current():
                    return denied
                state, action = _transition(
                    _read(db, key), initial, target, answers, stamp.hex(), operation, ack
                )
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
