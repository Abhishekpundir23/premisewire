"""Canonical, independently reproducible statements about one observed interval."""

from hashlib import sha256

from .model import WireError
from .observer import _Message
from .protocol import make_event, parse, render
from .review_interval import review_interval

MAX_STATEMENT = 4096
_FIELDS = {"current": "checks.pass", "continuous": "checks.steady", "citation": "citation.matches"}
_RULES = """source observer interval.checked checks.pass checks.steady citation.matches
rule same report.unchanged <- checks.pass & checks.steady & citation.matches
rule failed !report.unchanged <- !checks.pass
rule interrupted !report.unchanged <- !checks.steady
rule replaced !report.unchanged <- !citation.matches
rule restored checks.recovered <- checks.pass & !checks.steady
rule steady !checks.recovered <- checks.steady
rule failing !checks.recovered <- !checks.pass
"""


def interval_wire(
    feed: _Message, *, case_id: str, expected: str, opening: dict, grant: str
) -> str | None:
    """Return a standalone program for this snapshot, or no program on denial."""
    row = review_interval(feed, case_id=case_id, expected=expected, opening=opening, grant=grant)
    if row["action"] == "deny":
        return None

    # A new checkpoint or target defines a separate snapshot. Preserve its binding
    # even when every answer is unknown and there are no answer assertions.
    evidence = f"{row['case']} {row['offset']}..{row['revision']} sha256 {row['digest']}"
    name = "interval." + sha256(evidence.encode()).hexdigest()[:55]
    policy, _ = parse(f"wire 1 {name}\n{_RULES}")
    claims = ["interval.checked"]
    for field, atom in _FIELDS.items():
        if row[field] != "unknown":
            claims.append(atom if row[field] == "yes" else "!" + atom)
    events = []
    for claim in claims:
        events.append(make_event(policy, events, "observer", "assert", claim, evidence))
    return render(policy, events)


def verify_interval_wire(
    proposed: bytes, feed: _Message, *, case_id: str, expected: str, opening: dict, grant: str
) -> str | None:
    """Recompute locally and require a byte-for-byte match before returning the local copy."""
    local = interval_wire(feed, case_id=case_id, expected=expected, opening=opening, grant=grant)
    if local is None:
        return None
    if type(proposed) is not bytes or proposed != local.encode("utf-8"):
        raise WireError("statement does not match the authorized interval")
    return local
