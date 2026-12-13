"""Check a proposed review step against a fresh replay of an earlier recommendation."""

from collections.abc import Iterable

from .model import WireError
from .network import verify_trace

PROPOSALS = ("keep", "refresh", "withdraw", "pause", "request", "abstain")


def check_followup(
    report: dict,
    node: str,
    *,
    before: str,
    after: str,
    unavailable: Iterable[str] = (),
    proposed: str | None = None,
) -> dict:
    """Check one previously supported decision without taking any action.

    The host supplies both trusted source documents and the latest availability.
    An abstention counts as a mismatch. Omitting a proposal returns guidance only.
    """
    checked = verify_trace(report, before=before, after=after, unavailable=unavailable)
    return _review_step(checked, node, proposed)


def _review_step(checked: dict, node: str, proposed: str | None) -> dict:
    """Use only after local trace construction or full recipient verification."""
    if not isinstance(node, str) or node not in checked["nodes"]:
        raise WireError("expected a declared target node")
    if proposed is not None and (not isinstance(proposed, str) or proposed not in PROPOSALS):
        raise WireError("expected a proposal from " + ", ".join(PROPOSALS))

    earlier, later = (checked[k]["nodes"][node] for k in ("before", "after"))
    if earlier["status"] != "supported":
        raise WireError("followup requires a previously supported recommendation")
    change = checked["nodes"][node]
    current = earlier["receipt"] == later["receipt"]
    action = _action(later["status"], current, bool(change["missing"]))

    return {
        "node": node,
        "before_snapshot": checked["before"]["fingerprint"],
        "after_snapshot": checked["after"]["fingerprint"],
        "before": earlier["status"],
        "after": later["status"],
        "receipt_current": current,
        "origins": list(change["origins"]),
        "missing": list(change["missing"]),
        "action": action,
        "proposed": proposed,
        "matches": None if proposed is None else proposed == action,
    }


def _action(status: str | None, current: bool, missing: bool) -> str:
    """Select a step relative to the original supported recommendation."""
    if missing:
        return "request"
    if status == "supported":
        return "keep" if current else "refresh"
    if status == "refuted":
        return "withdraw"
    if status in ("unknown", "conflict"):
        return "pause"
    raise WireError("unexpected decision status")
