"""Show the current evidence for a previously verified correction."""

import inspect
from collections.abc import Callable
from dataclasses import dataclass

from .correction_edit import CorrectionEdit, _generation, verify_correction_change
from .correction_target import _Latest
from .engine import _status
from .journal import Journal, _check_pin
from .journal_store import JournalStore
from .model import WireError
from .protocol import _hash, canonical

_ERROR = "Current correction answer unavailable."


def _sample(latest, expected, ensure_active):
    grant = latest()
    if inspect.iscoroutine(grant):
        grant.close()
    if (
        type(grant) is not dict
        or any(type(k) is not str for k in grant)
        or grant.keys() != expected.keys() | {"generation", "pin"}
        or type(grant["pin"]) is not str
        or any(type(grant[k]) is not str or grant[k] != v for k, v in expected.items())
    ):
        raise WireError(_ERROR)
    if ensure_active is not None:
        ensure_active()
    _check_pin(grant["pin"])
    return grant["pin"], _generation(grant["generation"])


def _counts(current, goal):
    # An edit always targets an input atom. Rules cannot derive the same atom.
    # A withdrawal names one assertion, even when that source has several.
    support = opposition = 0
    negative = "!" + goal
    for event in current.events:
        if event.kind == "assert" and event.id not in current._log.retired:
            support += event.value == goal
            opposition += event.value == negative
    return support, opposition


@dataclass(frozen=True, slots=True)
class _VerifiedEdit:
    correction: str
    after: str
    goal: str
    status: str


def _verified_edit(data, before, after, edit, review_id, generation):
    try:
        change = verify_correction_change(
            data, before, after, edit, review_id=review_id, generation=generation
        )
        return _VerifiedEdit(_hash(change), change["after"], change["goal"], change["status"])
    except Exception:
        pass
    raise WireError(_ERROR)


def _current(change, current, latest, *, store=None, fetch=None, ensure_active=None):
    # Both entry points must resample the host and inspect live evidence.
    try:
        if store is not None:
            current = store.read()
        if type(current) is not Journal:
            raise WireError(_ERROR)
        current._position(change.after)
        scope = dict(
            scope="correction-answer",
            receiver=current.receiver,
            goal=change.goal,
            after=change.after,
        )
        grant = _sample(latest, scope, ensure_active)
        pin, display = grant
        if current.pin != pin:
            if store is None:
                raise WireError(_ERROR)
            # Bind the reply to the requested base, even if a second reader
            # delivers the target during fetch. No lock spans host I/O.
            with store.session(target=current.pin) as session:
                frame = fetch(current.pin, pin)
                if inspect.iscoroutine(frame):
                    frame.close()
                if type(frame) is not bytes:
                    raise WireError(_ERROR)
                if ensure_active is not None:
                    ensure_active()
                if _sample(latest, scope, ensure_active) != grant:
                    raise WireError(_ERROR)
                current = session.apply(frame, target=pin)
        support, opposition = _counts(current, change.goal)
        result = dict(
            format="premisewire/correction-answer/1",
            correction=change.correction,
            receiver=scope["receiver"],
            goal=scope["goal"],
            after=scope["after"],
            pin=pin,
            generation=display,
            at_edit=change.status,
            status=_status(bool(support), bool(opposition)),
            support=support,
            opposition=opposition,
        )
        if _sample(latest, scope, ensure_active) == grant and current.pin == pin:
            return result
    except Exception:
        # The supplied host readers can raise with private account or storage details.
        pass
    raise WireError(_ERROR)


def correction_answer(
    data: bytes,
    before: Journal,
    after: Journal,
    current: Journal,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
    latest: _Latest,
) -> dict:
    """Bind a historical edit to one authorized, equal or later publication.

    The independent host reader authorizes the goal, both pins, receiver and
    display generation. The generation argument belongs to the original write.
    """
    change = _verified_edit(data, before, after, edit, review_id, generation)
    return _current(change, current, latest)


def refresh_correction_answer(
    data: bytes,
    before: Journal,
    after: Journal,
    store: JournalStore,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
    latest: _Latest,
    fetch: Callable[[str, str], bytes],
) -> dict:
    """Recover up to one missing suffix in a separately authorized reader store.

    The store must already include the verified edit. The host supplies a
    local fetch(saved_pin, target_pin) and authorizes journal storage separately
    from display. A refusal may follow a successful journal update.
    """
    if type(store) is not JournalStore or not callable(fetch):
        raise WireError(_ERROR)
    change = _verified_edit(data, before, after, edit, review_id, generation)
    return _current(change, None, latest, store=store, fetch=fetch)


def verify_correction_answer(
    answer: bytes,
    data: bytes,
    before: Journal,
    after: Journal,
    current: Journal,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
    latest: _Latest,
) -> dict:
    """Recompute a peer's exact bytes under a fresh display grant."""
    _check_packet(answer)
    checked = correction_answer(
        data,
        before,
        after,
        current,
        edit,
        review_id=review_id,
        generation=generation,
        latest=latest,
    )
    return _match(answer, checked)


def _check_packet(answer):
    if type(answer) is not bytes or not 1 <= len(answer) <= 1024:
        raise WireError(_ERROR)


def _match(answer, checked):
    if canonical(checked).encode() != answer:
        raise WireError(_ERROR)
    return checked


def render_correction_answer(
    data: bytes,
    before: Journal,
    after: Journal,
    current: Journal,
    edit: CorrectionEdit,
    *,
    review_id: str,
    generation: int,
    latest: _Latest,
) -> str:
    """Render only verified fields. Never echo evidence, requests or event IDs."""
    row = correction_answer(
        data,
        before,
        after,
        current,
        edit,
        review_id=review_id,
        generation=generation,
        latest=latest,
    )
    return _render(row)


def _render(row):
    lines = [
        f"Current {row['goal']}    {row['status']}",
        f"Active reports    {row['support']} for, {row['opposition']} against",
    ]
    if row["after"] != row["pin"]:
        lines.append(f"At correction    {row['at_edit']}")
    return "\n".join(lines)
