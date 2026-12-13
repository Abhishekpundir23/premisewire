"""Bind a read-only response to a review and check it again when it arrives."""

from collections.abc import Iterable

from .followup import _review_step
from .model import WireError
from .network import (
    _capture,
    _check_extension,
    _compare_captures,
    _pair,
    _parse_network,
    _unavailable,
    trace_network,
)
from .protocol import NAME, canonical

# Even with two 48-character identifiers, the canonical reply fits in 1 KiB.
MAX_REPLY = 1024


def _issue(report: dict, node: str, request: str) -> dict:
    if not isinstance(request, str) or not NAME.fullmatch(request):
        raise WireError("expected a lowercase request identifier of at most 48 characters")
    step = _review_step(report, node, None)
    if step["missing"]:
        raise WireError("cannot issue a reply with missing inputs")
    return {
        "format": "premisewire/reply/1",
        "request": request,
        "node": node,
        "before_snapshot": step["before_snapshot"],
        "reviewed_snapshot": step["after_snapshot"],
        "before_receipt": report["before"]["nodes"][node]["receipt"],
        "reviewed_receipt": report["after"]["nodes"][node]["receipt"],
        "status": step["after"],
        "action": step["action"],
    }


def issue_reply(
    before: str,
    reviewed: str,
    node: str,
    *,
    request: str,
    unavailable: Iterable[str] = (),
) -> dict:
    """Return the checked step for a supported baseline and an available review target.

    The caller assigns a distinct request ID and retains both histories. The reply
    contains no observations. Serialize it with canonical() for transport.
    """
    report = trace_network(before, reviewed, unavailable=unavailable)
    return _issue(report, node, request)


def _matches(reply: dict | str | bytes, expected: dict) -> bool:
    # Nothing in the supplied reply selects a document, node or request.
    if isinstance(reply, dict):
        return reply.keys() == expected.keys() and all(
            isinstance(reply[k], str) and reply[k] == v for k, v in expected.items()
        )
    if not isinstance(reply, (str, bytes)) or len(reply) > MAX_REPLY:
        return False
    wire = canonical(expected)
    if isinstance(reply, bytes):
        return reply in (wire.encode(), (wire + "\n").encode())
    return reply in (wire, wire + "\n")


def verify_reply(
    reply: dict | str | bytes,
    node: str,
    *,
    request: str,
    before: str,
    reviewed: str,
    latest: str,
    reviewed_unavailable: Iterable[str] = (),
    unavailable: Iterable[str] = (),
    expected_latest: str | None = None,
) -> dict:
    """Check the expected review and the target's dependencies at delivery.

    Supply three trusted ordered histories and the request and target from the
    receiver's own records. An optional independently obtained latest fingerprint
    pins the delivery checkpoint. No call consumes a request ID or takes action.
    """
    old, middle = _pair(before, reviewed)
    start = _capture(old, set())
    at_review = _capture(middle, _unavailable(middle, reviewed_unavailable))
    issued = _issue(_compare_captures(start, at_review, middle), node, request)
    if not _matches(reply, issued):
        raise WireError("reply differs from the expected request, target or review")

    # A common baseline alone cannot rule out a rolled-back or forked review.
    new = _parse_network(latest)
    _check_extension(middle, new)
    end = _capture(new, _unavailable(new, unavailable))
    if expected_latest is not None and (
        not isinstance(expected_latest, str) or expected_latest != end["fingerprint"]
    ):
        raise WireError("latest snapshot differs from the expected checkpoint")

    # The prescribed actions share a baseline. Freshness compares the other
    # two endpoints, including changes on paths with alternative support.
    step = _review_step(_compare_captures(start, end, new), node, None)
    change = _compare_captures(at_review, end, new)["nodes"][node]
    return _delivery(issued, end, step["action"], change["origins"], change["missing"])


def _delivery(issued: dict, end: dict, action: str, origins: list, missing: list) -> dict:
    """Represent a recheck identically for full replay and the persistent inbox."""
    node = issued["node"]
    latest = end["nodes"][node]
    current = issued["reviewed_receipt"] == latest["receipt"]
    return {
        "format": "premisewire/delivery/1",
        "request": issued["request"],
        "node": node,
        "before_snapshot": issued["before_snapshot"],
        "reviewed_snapshot": issued["reviewed_snapshot"],
        "latest_snapshot": end["fingerprint"],
        "reviewed_receipt": issued["reviewed_receipt"],
        "latest_receipt": latest["receipt"],
        "reviewed_status": issued["status"],
        "latest_status": latest["status"],
        "issued_action": issued["action"],
        "required_action": action,
        "same_snapshot": issued["reviewed_snapshot"] == end["fingerprint"],
        "same_action": issued["action"] == action,
        "state": "blocked" if missing else "current" if current else "stale",
        "current": current,
        "origins": origins,
        "missing": missing,
    }
