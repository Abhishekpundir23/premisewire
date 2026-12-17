"""Offline review of an existing note. Never issue an answer or consume a turn."""

from collections.abc import Callable

from .challenge import _pin
from .model import WireError
from .observer import MAX_SAMPLES, _checked, _digest, _Message
from .scope import _FIELDS, GRANTS
from .tracked import _case, _revision


def _assess(
    load: Callable[[], _Message],
    *,
    case_id: str,
    expected: str,
    opening: dict,
    baseline: str,
    select: str,
    grant: str,
    confirmed: str | None,
) -> dict:
    """Validate host options before opening evidence, including in the CLI."""
    _case(case_id)
    _pin(expected)
    _pin(baseline)
    if type(opening) is not dict or set(opening) != {"case", "revision", "digest", "fingerprint"}:
        raise WireError("expected the original observer head")
    revision = _revision(opening["revision"])
    if _case(opening["case"]) != case_id or revision > MAX_SAMPLES:
        raise WireError("invalid opening case or revision")
    original = _pin(opening["fingerprint"])
    prefix = _pin(opening["digest"])
    if type(select) is not str or select not in _FIELDS:
        raise WireError("expected the original selection")
    if type(grant) is not str or grant not in GRANTS:
        raise WireError("expected an independent grant for this review")
    if confirmed is not None and (type(confirmed) is not str or confirmed not in _FIELDS):
        raise WireError("expected a confirmed selection or None")

    if grant not in (select, "both"):
        return dict(action="deny", reason="denied", changed=[])
    if confirmed is None:
        return dict(action="ask", reason="unconfirmed", changed=[])
    if confirmed != select:
        return dict(action="ask", reason="mismatch", changed=[])

    feed, pins = _checked(load(), authorized=(case_id, expected))
    if (
        revision > len(pins)
        or pins[revision - 1] != original
        or _digest(case_id, pins[:revision]) != prefix
    ):
        raise WireError("the reviewed history is not a prefix of the authorized target")
    samples = feed["samples"]
    if baseline not in pins[:revision]:
        raise WireError("original baseline missing from opening history")
    receipt = samples[pins.index(baseline)]["receipt"]
    if samples[-1] is None:
        return dict(action="wait", reason="unavailable", changed=[])
    later = samples[revision:]
    if None in later:
        return dict(action="ask", reason="interrupted", changed=[])

    def value(sample: dict, field: str):
        if field == "status":
            return sample["status"]
        # Compare currency against the same receipt throughout the interval.
        return receipt == sample["receipt"]

    changed = []
    for field in _FIELDS[select]:
        initial = value(samples[revision - 1], field)
        if any(value(step, field) != initial for step in later):
            changed.append(field)
    if changed:
        return dict(action="ask", reason="changed", changed=changed)
    return dict(action="retain", reason="unchanged", changed=[])


def assess_review(
    feed: _Message,
    *,
    case_id: str,
    expected: str,
    opening: dict,
    baseline: str,
    select: str,
    grant: str,
    confirmed: str | None,
) -> dict:
    """Check continuity of a previously confirmed field selection on a pinned run.

    Supply the trusted opening observer head, a separate current comparison
    grant and the caller's original selection (None if it cannot be confirmed).
    Bind the comparison to the original baseline fingerprint. Host guidance only.
    """
    return _assess(
        lambda: feed,
        case_id=case_id,
        expected=expected,
        opening=opening,
        baseline=baseline,
        select=select,
        grant=grant,
        confirmed=confirmed,
    )
