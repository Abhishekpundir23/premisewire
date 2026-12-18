"""Read-only answers about checks since a trusted passing review checkpoint."""

from .challenge import _pin
from .model import WireError
from .observer import _checked, _digest, _Message
from .protocol import canonical
from .scope import GRANTS
from .tracked import _case, _revision

_CURRENT = {"supported": "yes", "refuted": "no", "unknown": "unknown"}


def _continuous(samples: list, offset: int) -> str:
    """A refutation settles the interval even if some observations are missing."""
    attempt = samples[offset - 1]["attempt"]
    answer = "yes"
    for sample in samples[offset:]:
        if sample is None:
            answer = "unknown"
            continue
        if sample["status"] == "refuted":
            return "no"
        if sample["status"] == "unknown" or sample["attempt"] > attempt + 1:
            answer = "unknown"
        attempt = sample["attempt"]
    return answer


def review_interval(
    feed: _Message, *, case_id: str, expected: str, opening: dict, grant: str
) -> dict:
    """Check the inclusive observed interval. The host supplies both trusted heads and grant."""
    if type(grant) is not str or grant not in GRANTS:
        raise WireError("expected an independent grant for this review")
    if grant != "both":
        return {"action": "deny"}

    _case(case_id)
    _pin(expected)
    if type(opening) is not dict or set(opening) != {"case", "revision", "fingerprint", "digest"}:
        raise WireError("expected an observer head")
    if _case(opening["case"]) != case_id:
        raise WireError("opening belongs to another case")
    offset = _revision(opening["revision"])
    fingerprint = _pin(opening["fingerprint"])
    prefix = _pin(opening["digest"])

    target, pins = _checked(feed, authorized=(case_id, expected))
    if (
        offset > len(pins)
        or pins[offset - 1] != fingerprint
        or _digest(case_id, pins[:offset]) != prefix
    ):
        raise WireError("opening does not match the authorized history")
    samples = target["samples"]
    first, latest = samples[offset - 1], samples[-1]
    if first is None or first["status"] != "supported":
        raise WireError("expected a passing opening capture")

    current = citation = "unknown"
    if latest is not None:
        current = _CURRENT[latest["status"]]
        same = canonical(first["receipt"]) == canonical(latest["receipt"])
        citation = "yes" if same else "no"
    return dict(
        action="checked",
        case=case_id,
        digest=expected,
        offset=offset,
        revision=len(samples),
        current=current,
        continuous=_continuous(samples, offset),
        citation=citation,
    )
