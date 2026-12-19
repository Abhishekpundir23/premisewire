"""Evaluate independently approved interval rules at each end of a handoff."""

from hashlib import sha256

from .challenge import _pin
from .model import WireError
from .observer import _Message
from .protocol import canonical, make_event, parse, render
from .review_interval import review_interval
from .runtime import evaluate

KINDS = ("json", "program", "stamp")
MAX_POLICY = 8192
MAX_DELIVERY = 12288
_DOMAIN = b"premisewire/interval-decision/1\n"
_FIELDS = {"current": "checks.pass", "continuous": "checks.steady", "citation": "citation.matches"}
_INPUTS = ("interval.checked", *_FIELDS.values())


def _policy(raw, digest, goal):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_POLICY or not raw.isascii():
        raise WireError("expected a bounded ASCII interval policy")
    if sha256(raw).hexdigest() != _pin(digest):
        raise WireError("interval policy differs from the approved digest")
    return _parse_policy(raw, goal)


def _parse_policy(raw, goal):
    policy, events = parse(raw.decode("ascii"))
    if (
        events
        or policy.sources != {"observer": _INPUTS}
        or not 1 <= len(policy.rules) <= 32
        or render(policy, ()).encode() != raw
    ):
        raise WireError("expected canonical observer policy with 1–32 rules and no events")
    if type(goal) is not str or goal not in {r.head.removeprefix("!") for r in policy.rules}:
        raise WireError("expected an unsigned goal derived by this policy")
    return policy


def _run(feed, policy, *, case_id, expected, opening, grant, policy_digest, goal):
    row = review_interval(feed, case_id=case_id, expected=expected, opening=opening, grant=grant)
    if row["action"] == "deny":
        return row, None
    rules = _policy(policy, policy_digest, goal)
    evidence = (
        f"{row['case']} {row['offset']}..{row['revision']} sha256 {row['digest']} goal {goal}"
    )
    claims = ["interval.checked"]
    for field, atom in _FIELDS.items():
        if row[field] != "unknown":
            claims.append(atom if row[field] == "yes" else "!" + atom)
    events = []
    for claim in claims:
        events.append(make_event(rules, events, "observer", "assert", claim, evidence))
    result = evaluate(rules, events, goal)
    row.update(
        policy=policy_digest,
        goal=goal,
        status=result["status"],
        fired=sorted(r["id"] for r in result["rules"] if r["fired"]),
    )
    return row, (rules, events)


def interval_decision(
    feed: _Message,
    policy: bytes,
    *,
    case_id: str,
    expected: str,
    opening: dict,
    grant: str,
    policy_digest: str,
    goal: str,
) -> dict:
    """Check evidence, apply the host's rule and return the conclusion and active rules."""
    row, _ = _run(
        feed,
        policy,
        case_id=case_id,
        expected=expected,
        opening=opening,
        grant=grant,
        policy_digest=policy_digest,
        goal=goal,
    )
    return row


def _delivery(kind, row, snapshot):
    if snapshot is None:
        return None
    if type(kind) is not str or kind not in KINDS:
        raise WireError("unknown interval delivery format")
    if kind == "program":
        return render(*snapshot).encode()
    payload = (canonical(row) + "\n").encode()
    if kind == "stamp":
        return sha256(_DOMAIN + payload).digest()
    return payload


def offer_interval(feed: _Message, policy: bytes, kind: str, **host) -> bytes | None:
    """Produce one decision in the selected encoding. No delivery on denial."""
    return _delivery(kind, *_run(feed, policy, **host))


def verify_interval(proposed: bytes, feed: _Message, policy: bytes, kind: str, **host) -> dict:
    """Recompute from current trusted inputs. Never execute an incoming program."""
    row, snapshot = _run(feed, policy, **host)
    if snapshot is not None:
        expected = _delivery(kind, row, snapshot)
        if type(proposed) is not bytes or proposed != expected:
            raise WireError("interval delivery differs")
    return row
