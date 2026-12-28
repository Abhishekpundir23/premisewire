"""Publish an explicitly approved change to one reviewed assertion in a local replica."""

import inspect
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace

from .correction_choices import _local_id, answer_correction_choices
from .correction_expansion import answer_expanded_choices
from .correction_queue import _MAX_SEQUENCE, CorrectionQueue, _lookup
from .correction_target import _Latest
from .journal import Journal, _fork
from .model import WireError
from .protocol import NAME, _check_evidence, _hash, canonical
from .store import Replica, _boundaries

_FORMAT = "premisewire/correction-edit/1"
_ERROR = "correction storage unavailable"


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class CorrectionEdit:
    """Independent host intent. None withdraws the selection without a replacement."""

    conversation: str
    sequence: int
    stage: str
    writer: str
    target: str
    request: str
    replacement: str | None
    evidence: str


def _validate(edit):
    if (
        type(edit) is not CorrectionEdit
        or type(edit.sequence) is not int
        or not 1 <= edit.sequence <= _MAX_SEQUENCE
        or type(edit.stage) is not str
        or edit.stage not in ("short", "all", "expanded")
        or any(
            type(v) is not str or not NAME.fullmatch(v) for v in (edit.conversation, edit.writer)
        )
        or not _local_id(edit.target, edit.writer)
        or (edit.replacement is not None and type(edit.replacement) is not str)
        or type(edit.request) is not str
        or type(edit.evidence) is not str
    ):
        raise WireError("expected an exact correction intent")
    _check_evidence(edit.request)
    _check_evidence(edit.evidence)
    return replace(edit)


def _review_id(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{32}", value):
        raise WireError("expected the original review queue identity")
    return value


def correction_queue_id(queue: CorrectionQueue) -> str:
    """Identify the trusted review database. The ID alone grants no access."""
    if type(queue) is not CorrectionQueue:
        raise WireError("expected a correction queue")
    with queue._transaction():
        return _review_id(queue._identity)


def _generation(value):
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise WireError("expected a write grant generation")
    return value


def _grant(permission, pin, writer):
    try:
        state = permission()
        if inspect.iscoroutine(state):
            state.close()
    except Exception:
        raise WireError("write permission unavailable") from None
    if (
        type(state) is not dict
        or any(type(k) is not str for k in state)
        or state.keys() != {"scope", "writer", "pin", "generation"}
        or any(type(state[k]) is not str for k in ("scope", "writer", "pin"))
        or state["scope"] != "correction-write"
        or state["writer"] != writer
        or state["pin"] != pin
    ):
        raise WireError("expected current correction write permission")
    return _generation(state["generation"])


def _project(before, edit, review_id, generation):
    log = _fork(before._log)
    target = log.by_id.get(edit.target)
    if target is None or target.kind != "assert":
        raise WireError("expected a reviewed assertion")
    goal = target.value.removeprefix("!")
    changes = [log.issue(edit.writer, "retract", edit.target, edit.evidence)]
    if edit.replacement is not None:
        if edit.replacement != (goal if target.value.startswith("!") else "!" + goal):
            raise WireError("expected the opposite literal for the same claim")
        changes.append(log.issue(edit.writer, "assert", edit.replacement, edit.evidence))
    ids = [e.id for e in changes]
    after = Journal(
        log.policy,
        before.receiver,
        log.by_id.values(),
        boundaries=[*before.boundaries, dict(kind="commit", events=ids)],
    )
    trace = after.visibility(goal, since=before.pin)
    change = dict(
        format=_FORMAT,
        context=_hash([_FORMAT, review_id, generation, asdict(edit)]),
        before=before.pin,
        after=after.pin,
        goal=goal,
        prior=trace["before"],
        status=trace["after"],
        events=ids,
    )
    return change, changes


def _packet(data):
    if type(data) is not bytes or not 1 <= len(data) <= 1024:
        raise WireError("expected at most 1024 correction edit bytes")


def verify_correction_change(
    data: bytes,
    before: Journal,
    after: Journal,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
) -> dict:
    """Check exactly one publication between independently trusted journal boundaries."""
    _packet(data)
    if type(before) is not Journal or type(after) is not Journal:
        raise WireError("expected two local journals")
    change, _ = _project(before, _validate(edit), _review_id(review_id), _generation(generation))
    if after.pin != change["after"] or canonical(change).encode() != data:
        raise WireError("journal change differs from the approved correction")
    return change


def _journal(replica, db, receiver):
    events = tuple(replica._load(db).by_id.values())
    if events and db.execute("SELECT min(arrival),max(arrival) FROM pw_events").fetchone() != (
        1,
        len(events),
    ):
        raise WireError("invalid replica arrival history")
    groups = [
        dict(kind=kind, events=[e.id for e in rows]) for kind, rows in _boundaries(db, events)
    ]
    return Journal(replica.policy, receiver, events, boundaries=groups)


@contextmanager
def _stores(replica, queue, receiver, edit, *, write):
    if type(replica) is not Replica or type(queue) is not CorrectionQueue:
        raise WireError("expected a replica and review queue")
    if type(receiver) is not str or not NAME.fullmatch(receiver):
        raise WireError("expected a receiver name")
    try:
        paths = replica.path, queue.path
        files = tuple(p.stat() for p in paths)
        if os.path.samestat(*files):
            raise WireError("expected separate replica and review queue files")
        with replica._transaction(write=write) as db, queue._transaction() as review:
            review_id = _review_id(queue._identity)
            current = _journal(replica, db, receiver)
            row = _lookup(review, edit.conversation)
            if (
                row["sequence"] != edit.sequence
                or row["stage"] != edit.stage
                or row["selection"] != edit.target
                or ("expanded" if row["more"] is not None else row["view"]) != edit.stage
            ):
                raise WireError("expected the original recorded correction choice")
            if type(row["menu"]) is not bytes or any(
                (type(row[k]) is not bytes if edit.stage == "expanded" else row[k] is not None)
                for k in ("more", "display")
            ):
                raise WireError("invalid saved correction menu")
            yield db, current, row, review_id
            if queue._identity != review_id or paths != (replica.path, queue.path):
                raise WireError(_ERROR)
            if not all(os.path.samestat(f, p.stat()) for f, p in zip(files, paths, strict=True)):
                raise WireError(_ERROR)
    except (sqlite3.Error, OSError):
        raise WireError(_ERROR) from None


def _review(row, current, edit, latest):
    # Reconstruct the exact menu under current display permission. A queue
    # sequence by itself never establishes that this target is still eligible.
    args = current, edit.request, edit.target
    if edit.stage == "expanded":
        answer_expanded_choices(
            row["display"], row["menu"], row["more"], *args, writer=edit.writer, latest=latest
        )
    else:
        answer_correction_choices(
            row["menu"], *args, writer=edit.writer, view=edit.stage, latest=latest
        )


def _binding(row):
    return _hash(
        [
            row["view"],
            *[None if row[k] is None else row[k].hex() for k in ("menu", "more", "display")],
        ]
    )


def preview_correction(
    replica: Replica,
    queue: CorrectionQueue,
    edit: CorrectionEdit,
    *,
    receiver: str,
    latest: _Latest,
    permission: _Latest,
) -> dict:
    """Compute the projected outcome without writing. Show the exact intent alongside it."""
    edit = _validate(edit)
    with _stores(replica, queue, receiver, edit, write=False) as (_, current, row, review_id):
        generation = _grant(permission, current.pin, edit.writer)
        _review(row, current, edit, latest)
        change, _ = _project(current, edit, review_id, generation)
        if _grant(permission, current.pin, edit.writer) != generation:
            raise WireError("write permission changed during preview")
        return change


def confirm_correction(
    replica: Replica,
    queue: CorrectionQueue,
    edit: CorrectionEdit,
    data: bytes,
    *,
    receiver: str,
    latest: _Latest,
    permission: _Latest,
    approved: bool,
) -> dict:
    """Apply the exact preview once. Reconfirm only at its original closing pin."""
    if approved is not True:
        raise WireError("explicit approval required")
    _packet(data)
    edit = _validate(edit)
    with _stores(replica, queue, receiver, edit, write=True) as (db, current, row, review_id):
        generation = _grant(permission, current.pin, edit.writer)
        key = review_id, edit.conversation
        db.execute("""CREATE TABLE IF NOT EXISTS pw_correction_edits (
            review TEXT NOT NULL, conversation TEXT NOT NULL,
            binding TEXT NOT NULL, packet BLOB NOT NULL,
            PRIMARY KEY(review,conversation)) WITHOUT ROWID""")
        saved = db.execute(
            "SELECT binding,packet FROM pw_correction_edits WHERE review=? AND conversation=?", key
        ).fetchone()
        if saved is not None:
            # The display was consumed at the opening pin. Replaying its grant
            # against the closing pin would incorrectly require a stale grant.
            if saved != (_binding(row), data) or not current.boundaries:
                raise WireError("different correction already recorded")
            last = len(current.boundaries[-1]["events"])
            before = Journal(
                replica.policy, receiver, current.events[:-last], boundaries=current.boundaries[:-1]
            )
            change = verify_correction_change(
                data, before, current, edit, review_id=review_id, generation=generation
            )
            outcome = "duplicate"
        else:
            _review(row, current, edit, latest)
            change, events = _project(current, edit, review_id, generation)
            if canonical(change).encode() != data:
                raise WireError("correction differs from the approved preview")
            # The two events and the retry record share one writer transaction.
            start = db.total_changes
            replica._save(db, events)
            db.execute(
                "INSERT INTO pw_correction_edits VALUES(?,?,?,?)", (*key, _binding(row), data)
            )
            if (
                db.total_changes - start != len(events) + 2
                or _journal(replica, db, receiver).pin != change["after"]
            ):
                raise WireError("incomplete correction write")
            outcome = "recorded"
        if _grant(permission, current.pin, edit.writer) != generation:
            raise WireError("write permission changed during confirmation")
    return dict(outcome=outcome, change=change)
