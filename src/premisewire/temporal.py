"""Separate a verified historical assessment from reliance at a later publication."""

from collections.abc import Iterable

from .acceptance import verify_acceptance
from .model import WireError
from .network import _capture, _pair, _scope, _unavailable


def _decision(status: str | None, same: bool | None) -> str:
    if status is None:
        return "wait"
    if status != "supported":
        return "reject"
    return "rely" if same else "refresh"


def assess_acceptance(
    wire: dict | str | bytes,
    *,
    authority: str,
    destination: str,
    request: str,
    node: str,
    before: str,
    reviewed: str,
    accepted: str,
    revision: int,
    latest: str | None,
    latest_revision: int | None,
    reviewed_unavailable: Iterable[str] = (),
    unavailable: Iterable[str] = (),
    latest_unavailable: Iterable[str] = (),
    expected_latest: str | None = None,
) -> dict:
    """Can the original recommendation and its archived evidence still be relied on?

    Supply an independently trusted latest publication from the same authority,
    or explicitly pass None for both latest arguments if it cannot be reached.
    This is a read-only comparison, current only through that publication.
    """
    historical = verify_acceptance(
        wire,
        authority=authority,
        destination=destination,
        request=request,
        node=node,
        before=before,
        reviewed=reviewed,
        accepted=accepted,
        revision=revision,
        reviewed_unavailable=reviewed_unavailable,
        unavailable=unavailable,
    )
    pin = historical["latest_snapshot"]
    prior = historical["latest_status"]
    if latest is None:
        if (
            latest_revision is not None
            or expected_latest is not None
            or not isinstance(latest_unavailable, Iterable)
            or isinstance(latest_unavailable, (str, bytes, dict))
            or any(True for _ in latest_unavailable)
        ):
            raise WireError("an unreachable authority cannot supply a partial publication")
        missing = []
        status = same = snapshot = None
        availability = "authority_unreachable"
    else:
        if type(latest_revision) is not int or not revision <= latest_revision < 2**53:
            raise WireError("expected a safe latest revision at or after acceptance")
        # Checking only the review prefix would allow a fork between review and acceptance.
        _, network = _pair(accepted, latest)
        absent = _unavailable(network, latest_unavailable)
        capture = _capture(network, absent)
        snapshot = capture["fingerprint"]
        if latest_revision == revision and pin != snapshot:
            raise WireError("different publications at the same authority revision")
        if expected_latest is not None and (
            not isinstance(expected_latest, str) or expected_latest != snapshot
        ):
            raise WireError("latest publication differs from expected fingerprint")
        missing = sorted(_scope(network, node) & absent)
        target = capture["nodes"][node]
        status = target["status"]
        same = None if missing else target["receipt"] == historical["latest_receipt"]
        availability = "missing_inputs" if missing else "available"
    return {
        "format": "premisewire/assessment/1",
        "authority": authority,
        "destination": destination,
        "request": request,
        "node": node,
        "at_acceptance": {
            "revision": revision,
            "snapshot": pin,
            "status": prior,
            "decision": _decision(prior, True),
        },
        "now": {
            "revision": latest_revision,
            "snapshot": snapshot,
            "status": status,
            "decision": _decision(status, same),
            "same_evidence": same,
            "availability": availability,
            "missing": missing,
        },
    }
