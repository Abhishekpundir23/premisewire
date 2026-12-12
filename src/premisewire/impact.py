"""Exact sensitivity to withdrawing one active observation at a time."""

from collections import defaultdict
from collections.abc import Iterable

from .engine import _atom, _graph, _status
from .model import Event, Policy, WireError
from .protocol import _Log


def impact(policy: Policy, events: Iterable[Event], goal: str) -> dict:
    """Find individual observations whose removal changes the goal's four-state verdict.

    Bit 0 is the observed world. Bit i > 0 represents a separate world where
    just assertion i is absent. Each signed literal owns a bitset, so one
    traversal of the policy DAG evaluates every single withdrawal together.
    """
    log = _Log(policy, events)
    graph = _graph(sorted(policy.rules, key=lambda r: r.id))
    atoms = sorted({atom for names in policy.sources.values() for atom in names} | set(graph))
    if not isinstance(goal, str) or goal not in atoms:
        raise WireError(f"expected a declared, unsigned goal, got {goal!r}")

    live = sorted(
        (e for e in log.by_id.values() if e.kind == "assert" and e.id not in log.retired),
        key=lambda e: e.id,
    )
    worlds = (1 << (len(live) + 1)) - 1
    support: dict[str, int] = defaultdict(int)
    for i, event in enumerate(live, start=1):
        # This assertion contributes to all worlds except the one removing it.
        # OR preserves the support of other assertions for the same sign.
        support[event.value] |= worlds ^ (1 << i)

    for rules in graph.values():
        for rule in rules:
            fires = worlds
            for literal in rule.body:
                opposite = _atom(literal) if literal.startswith("!") else "!" + literal
                fires &= support[literal] & ~support[opposite]
            support[rule.head] |= fires

    def status(bit: int) -> str:
        return _status(bool(support[goal] & bit), bool(support["!" + goal] & bit))

    def differs(bits: int) -> int:
        return worlds ^ bits if bits & 1 else bits

    changed = {a: differs(support[a]) | differs(support["!" + a]) for a in atoms}
    changes = []
    for i, event in enumerate(live, start=1):
        bit = 1 << i
        if changed[goal] & bit:
            changes.append(
                {
                    "id": event.id,
                    "value": event.value,
                    "status": status(bit),
                    "changed": [a for a in atoms if changed[a] & bit],
                }
            )
    return {"goal": goal, "status": status(1), "active_count": len(live), "changes": changes}
