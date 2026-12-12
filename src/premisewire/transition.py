"""Explain a changed verdict without merging the two histories."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace

from .engine import (
    _atom,
    _canonical_rules,
    _dependencies,
    _Graph,
    _graph,
    _propagate_masks,
    _status,
)
from .model import Event, Policy, WireError
from .protocol import _Log, policy_id

_Snapshot = tuple[Policy, Iterable[Event]]
_EXACT_LIMIT = 16
_DISPLAY_LIMIT = 8


def _active(log: _Log) -> set[str]:
    return {
        event.value
        for event in log.by_id.values()
        if event.kind == "assert" and event.id not in log.retired
    }


def _smallest(matches: int, names: list[str]) -> tuple[list[list[str]], int]:
    """Group matching world indices by the number of toggled inputs."""
    # Bit j of by_size[k] marks a subset j with k members. Adding a new
    # input duplicates the existing worlds, with one more change in each.
    by_size = [1]
    for i in range(len(names)):
        by_size.append(0)
        for k in range(i + 1, 0, -1):
            by_size[k] |= by_size[k - 1] << (1 << i)
    winners = next(matches & mask for mask in by_size if matches & mask)
    total = winners.bit_count()
    examples = []
    # The alphabetically first atom has the highest bit of a subset index.
    # Among equal sizes the largest index gives the lexicographically first set.
    for _ in range(min(total, _DISPLAY_LIMIT)):
        subset = winners.bit_length() - 1
        examples.append([a for i, a in enumerate(names) if subset & (1 << (len(names) - i - 1))])
        winners ^= 1 << subset
    return examples, total


def explain_transition(
    before: _Snapshot, after: _Snapshot, goal: str, *, allow_renamed_session: bool = False
) -> dict:
    """Find the fewest input state changes sufficient for the later verdict.

    Validate each history independently. Only opt into renamed sessions
    after matching the subjects and meanings of all inputs out of band.
    Mixed states are hypothetical and never form a history or a receipt.
    """
    for snapshot in (before, after):
        if (
            not isinstance(snapshot, tuple)
            or len(snapshot) != 2
            or not isinstance(snapshot[0], Policy)
            or not isinstance(snapshot[1], Iterable)
            or isinstance(snapshot[1], (str, bytes, dict))
        ):
            raise WireError("expected a (policy, events) snapshot")
    old = _Log(*before)
    # A single-use iterator shared by the two snapshots is exhausted now.
    # Validate its original contents again under the second policy.
    new = _Log(after[0], old.by_id.values() if before[1] is after[1] else after[1])
    if old.policy.name != new.policy.name and allow_renamed_session is not True:
        raise WireError("different sessions, use compare-github for GitHub attempts")
    if old.pid != policy_id(replace(new.policy, name=old.policy.name)):
        raise WireError("expected identical source permissions and rules across snapshots")
    graph = _graph(_canonical_rules(old.policy))
    inputs = {a for names in old.policy.sources.values() for a in names}
    if not isinstance(goal, str) or (goal not in inputs and goal not in graph):
        raise WireError(f"expected a declared, unsigned goal, got {goal!r}")

    return {
        "before_snapshot": old.digest(),
        "after_snapshot": new.digest(),
        **_explain_states(graph, goal, _active(old), _active(new)),
    }


def _explain_states(graph: _Graph, goal: str, start: set[str], end: set[str]) -> dict:
    """Find sufficient subsets in an already validated and aligned rule graph."""
    changed = sorted({_atom(literal) for literal in start ^ end})
    relevant = _dependencies(goal, graph)
    names = [a for a in changed if a in relevant]
    exact = len(names) <= _EXACT_LIMIT
    count = 1 << len(names) if exact else 2
    worlds = (1 << count) - 1
    # The world index selects which inputs take their later state. In the
    # large case evaluate only the endpoints, switching all inputs together.
    switched = {}
    for i, name in enumerate(reversed(names)):
        stride = 1 << i if exact else 1
        switched[name] = (worlds // ((1 << stride) + 1)) << stride

    support: dict[str, int] = defaultdict(int)
    for literal in start:
        support[literal] |= worlds ^ switched.get(_atom(literal), 0)
    for literal in end:
        support[literal] |= switched.get(_atom(literal), 0)
    _propagate_masks(graph, support, worlds)
    positive, negative = support[goal], support["!" + goal]
    last = 1 << (count - 1)
    first_status = _status(bool(positive & 1), bool(negative & 1))
    last_status = _status(bool(positive & last), bool(negative & last))
    result = {"before": first_status, "after": last_status, "changed": changed}
    if first_status == last_status:
        return dict(result, minimum=True, sets=[], total=0, truncated=False)
    if not exact:
        return dict(result, minimum=False, sets=[names], total=None, truncated=True)

    # Require agreement on both support bits, including unknown and conflict.
    matches = positive if positive & last else worlds ^ positive
    matches &= negative if negative & last else worlds ^ negative
    examples, total = _smallest(matches, names)
    return dict(result, minimum=True, sets=examples, total=total, truncated=total > len(examples))
