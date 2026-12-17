"""Identify the first reason to revisit one note under the receiver's own policy."""

from collections.abc import Callable
from itertools import pairwise

from .challenge import _pin
from .model import WireError
from .observer import _Message
from .protocol import _hash, canonical
from .recheck import _Comparison, _display_for, _History, _name, _versioned_note
from .scope import _FIELDS
from .tracked import _case

_FORMAT = "premisewire/review-cause/1"
MAX_CAUSE = 1024


def _first(history: _History, request: _Comparison, start: int) -> dict:
    """Stop at the first relevant edge. Never infer a change across missing evidence."""
    for revision, (a, b) in enumerate(pairwise(history.samples[start - 1 :]), start + 1):
        if b is None:
            return dict(kind="lost", revision=revision)
        if a is None:
            return dict(kind="restored", revision=revision)
        changes = {}
        for field in _FIELDS[request.select]:
            before = history.value(request, a, field)
            after = history.value(request, b, field)
            if before != after:
                changes[field] = [before, after]
        if changes:
            return dict(kind="change", revision=revision, fields=changes)
    raise WireError("fresh review has no corresponding transition")


def _explain(
    load: Callable[[], _Message], *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    _case(case_id)
    _pin(expected)
    _name(reviewer)
    if type(note) is not dict or "seen" not in note:
        raise WireError("expected a versioned note and its last display")
    options = note.copy()
    seen = options.pop("seen")
    record, request = _versioned_note(case_id, options)
    display = _display_for(record, seen)
    prior = display.seen
    # Freeze all host inputs before reading any untrusted delivery.
    context = _hash([_FORMAT, case_id, expected, reviewer, dict(record, seen=prior)])
    if isinstance(request, _Comparison):
        history = _History(load(), case_id, expected)
        decision = history.compare(request, display)
    else:
        decision = display.result(request, display.checkpoint(None, None), False)

    cause = None
    if decision["attention"] == "new":
        if prior and (display.grant != prior["grant"] or display.confirmed != prior["confirmed"]):
            cause = dict(kind="access")
        elif isinstance(request, _Comparison):
            cause = _first(history, request, prior["revision"] if prior else request.revision)
        else:
            cause = dict(kind="withheld")
    return dict(format=_FORMAT, context=context, attention=decision["attention"], cause=cause)


def explain_review(
    feed: _Message, *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    """Explain the first relevant change after a trusted display or opening.

    The trusted note supplies the review_updates fields and a version. Only
    new activity has a cause. This never marks a note seen or authorizes release.
    """
    return _explain(lambda: feed, case_id=case_id, expected=expected, reviewer=reviewer, note=note)


def _verify(packet: str | bytes, load: Callable[[], _Message], **host) -> dict:
    if type(packet) not in (str, bytes) or len(packet) > MAX_CAUSE:
        raise WireError("expected a review cause up to 1024 bytes")
    try:
        data = packet.encode() if isinstance(packet, str) else packet
    except UnicodeError as exc:
        raise WireError("invalid review cause text") from exc
    if len(data) > MAX_CAUSE:
        raise WireError("review cause exceeds 1024 bytes")
    expected = _explain(load, **host)
    # The only accepted payload is the recomputation, with at most one line feed.
    # No packet field ever supplies a grant, checkpoint, identity or feed digest.
    if data.removesuffix(b"\n") != canonical(expected).encode():
        raise WireError("review cause does not match the trusted context and history")
    return expected


def verify_review_cause(
    packet: str | bytes, feed: _Message, *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    """Recompute under independent host inputs and require exact canonical bytes."""
    return _verify(
        packet, lambda: feed, case_id=case_id, expected=expected, reviewer=reviewer, note=note
    )
