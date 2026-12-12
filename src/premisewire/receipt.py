"""Query-scoped receipts for downstream consumers."""

import re

from .model import Policy, WireError
from .protocol import _hash, policy_id
from .runtime import evaluate


def _active_facts(events, retired, dependencies):
    return {
        e.id: _hash([e.id, e.value, e.evidence])
        for e in events
        if e.kind == "assert" and e.id not in retired and e.value.removeprefix("!") in dependencies
    }


def receipt(policy: Policy, events, goal: str) -> dict:
    """Commit to the active observations in the complete dependency cone.

    Include inactive rule paths too. A new contrary observation can fire one.
    Do not hash an event's chain pointer here, as unrelated prior traffic
    must not change the meaning of an observation.
    """
    events = tuple(events)
    result = evaluate(policy, events, goal)
    dependencies = {goal}
    by_head = {}
    for rule in policy.rules:
        by_head.setdefault(rule.head.removeprefix("!"), set()).update(
            literal.removeprefix("!") for literal in rule.body
        )
    stack = [goal]
    while stack:
        for atom in by_head.get(stack.pop(), ()):
            if atom not in dependencies:
                dependencies.add(atom)
                stack.append(atom)
    retired = set(result["retracted"])
    facts = _active_facts(events, retired, dependencies)
    return {
        "format": "premisewire/receipt/1",
        "policy": policy_id(policy),
        "goal": goal,
        "status": result["status"],
        "facts": dict(sorted(facts.items())),
    }


def verify(policy: Policy, events, goal: str, previous: dict) -> dict:
    """Check a receipt against the caller's expected goal and *current* replica."""
    current = receipt(policy, events, goal)
    if (
        not isinstance(previous, dict)
        or set(previous) != set(current)
        or any(previous[k] != current[k] for k in ("format", "goal", "policy"))
        or not isinstance(previous["facts"], dict)
        or previous["status"] not in ("unknown", "conflict", "supported", "refuted")
    ):
        raise WireError("invalid receipt or different goal or policy")
    before, after = previous["facts"], current["facts"]
    for eid, fingerprint in before.items():
        if not isinstance(eid, str) or not isinstance(fingerprint, str):
            raise WireError("invalid receipt entry")
        agent, _, seq = eid.partition(":")
        if (
            agent not in policy.sources
            or not re.fullmatch(r"[1-9][0-9]{0,3}", seq)
            or int(seq) > 2048
            or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)
        ):
            raise WireError("invalid receipt entry")
    return {
        "current": current == previous,
        "goal": goal,
        "status": current["status"],
        "added": sorted(after.keys() - before.keys()),
        "withdrawn": sorted(before.keys() - after.keys()),
        "replaced": sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
    }
