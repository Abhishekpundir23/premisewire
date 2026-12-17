"""Identify the first reason to revisit one note under the receiver's own policy."""

from collections.abc import Callable
from itertools import pairwise

from .challenge import _pin
from .model import WireError
from .observer import _Message
from .protocol import _hash, canonical
from .recheck import (
    MAX_REVIEWS,
    _Comparison,
    _Display,
    _display_for,
    _History,
    _name,
    _versioned_note,
)
from .scope import _FIELDS
from .tracked import _case

_FORMAT = "premisewire/review-cause/1"
MAX_CAUSE = 1024
MAX_CAUSES = MAX_REVIEWS * MAX_CAUSE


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


def _result(
    context: str, request: _Comparison | dict, display: _Display, history: _History | None
) -> dict:
    prior = display.seen
    if isinstance(request, _Comparison):
        if history is None:
            raise WireError("eligible review requires a verified history")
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


def _explain_many(
    load: Callable[[], _Message], *, case_id: str, expected: str, reviews: list[dict]
) -> list[dict]:
    _case(case_id)
    _pin(expected)
    if type(reviews) is not list or not 1 <= len(reviews) <= MAX_REVIEWS:
        raise WireError(f"expected 1 to {MAX_REVIEWS} reviews")

    # Snapshot and gate the entire trusted queue before opening the feed.
    requests = {}
    eligible = False
    for item in reviews:
        if type(item) is not dict or set(item) != {"reviewer", "note"}:
            raise WireError("expected a reviewer and one versioned note")
        reviewer = _name(item["reviewer"])
        note = item["note"]
        if type(note) is not dict or "seen" not in note:
            raise WireError("expected a versioned note and its last display")
        options = note.copy()
        seen = options.pop("seen")
        record, request = _versioned_note(case_id, options)
        key = reviewer, record["id"]
        if key in requests:
            raise WireError("duplicate reviewer and note ID")
        display = _display_for(record, seen)
        context = _hash([_FORMAT, case_id, expected, reviewer, dict(record, seen=display.seen)])
        requests[key] = (context, request, display)
        eligible |= isinstance(request, _Comparison)

    history = _History(load(), case_id, expected) if eligible else None
    return [
        _result(context, request, display, history)
        for context, request, display in requests.values()
    ]


def _explain(
    load: Callable[[], _Message], *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    return _explain_many(
        load, case_id=case_id, expected=expected, reviews=[dict(reviewer=reviewer, note=note)]
    )[0]


def explain_review(
    feed: _Message, *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    """Explain the first relevant change after a trusted display or opening.

    The trusted note supplies the review_updates fields and a version. Only
    new activity has a cause. This never marks a note seen or authorizes release.
    """
    return _explain(lambda: feed, case_id=case_id, expected=expected, reviewer=reviewer, note=note)


def _body(packet: str | bytes, limit: int) -> bytes:
    if type(packet) not in (str, bytes) or len(packet) > limit:
        raise WireError(f"expected a review cause message up to {limit} bytes")
    try:
        data = packet.encode() if isinstance(packet, str) else packet
    except UnicodeError as exc:
        raise WireError("invalid review cause text") from exc
    if len(data) > limit:
        raise WireError(f"review cause message exceeds {limit} bytes")
    return data.removesuffix(b"\n")


def _verify(packet: str | bytes, load: Callable[[], _Message], **host) -> dict:
    body = _body(packet, MAX_CAUSE)
    expected = _explain(load, **host)
    # The only accepted payload is the recomputation, with at most one line feed.
    # No packet field ever supplies a grant, checkpoint, identity or feed digest.
    if body != canonical(expected).encode():
        raise WireError("review cause does not match the trusted context and history")
    return expected


def verify_review_cause(
    packet: str | bytes, feed: _Message, *, case_id: str, expected: str, reviewer: str, note: dict
) -> dict:
    """Recompute under independent host inputs and require exact canonical bytes."""
    return _verify(
        packet, lambda: feed, case_id=case_id, expected=expected, reviewer=reviewer, note=note
    )


def explain_reviews(
    feed: _Message, *, case_id: str, expected: str, reviews: list[dict]
) -> list[dict]:
    """Return ordered v1 packets for a trusted host, sharing only the verified history.

    Each host entry contains reviewer and note. Keep a mixed queue private
    and deliver each result only to its authorized recipient.
    """
    return _explain_many(lambda: feed, case_id=case_id, expected=expected, reviews=reviews)


def _verify_many(packets: str | bytes, load: Callable[[], _Message], **host) -> list[dict]:
    body = _body(packets, MAX_CAUSES)
    # The receiver chooses membership and order. Compare the whole array
    # before returning even the first row, including when every row is held.
    expected = _explain_many(load, **host)
    if body != canonical(expected).encode():
        raise WireError("review causes do not match the trusted queue and history")
    return expected


def verify_review_causes(
    packets: str | bytes, feed: _Message, *, case_id: str, expected: str, reviews: list[dict]
) -> list[dict]:
    """Recompute every entry and require an exact canonical JSON array, or fail as a unit."""
    return _verify_many(packets, lambda: feed, case_id=case_id, expected=expected, reviews=reviews)
