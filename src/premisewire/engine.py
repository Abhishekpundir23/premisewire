"""Evaluate a validated policy and explain which unresolved observations matter."""

from collections import defaultdict
from collections.abc import Iterable, Set
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from itertools import chain, islice, product

from .model import Event, Policy, Rule, WireError

_Graph = dict[str, list[Rule]]
_States = dict[str, str]


def _atom(literal: str) -> str:
    return literal.removeprefix("!")


def _wanted(literal: str) -> str:
    return "refuted" if literal.startswith("!") else "supported"


def _status(positive: bool, negative: bool) -> str:
    if positive:
        return "conflict" if negative else "supported"
    return "refuted" if negative else "unknown"


def _graph(rules: list[Rule]) -> _Graph:
    """Order by atom, so both signs are settled before any downstream rule."""
    groups: _Graph = defaultdict(list)
    for rule in rules:
        groups[_atom(rule.head)].append(rule)
    dependencies = {
        atom: sorted({_atom(x) for rule in group for x in rule.body})
        for atom, group in groups.items()
    }
    try:
        order = TopologicalSorter(dependencies).static_order()
        return {atom: groups[atom] for atom in order if atom in groups}
    except CycleError as exc:
        raise WireError("cyclic rule dependencies") from exc


def _propagate(inputs: _States, graph: _Graph) -> tuple[_States, set[str]]:
    states = inputs.copy()
    fired: set[str] = set()
    for atom, group in graph.items():
        heads = set()
        for rule in group:
            if all(states[_atom(x)] == _wanted(x) for x in rule.body):
                fired.add(rule.id)
                heads.add(rule.head)
        states[atom] = _status(atom in heads, "!" + atom in heads)
    return states, fired


def _propagate_masks(graph: _Graph, support: dict[str, int], worlds: int) -> None:
    """Derive signed support for parallel scenarios, one bit per scenario.

    The caller supplies the input masks in a dictionary that defaults to zero.
    A conflict blocks both signs in exactly the scenarios where it arises.
    """
    for rules in graph.values():
        for rule in rules:
            fires = worlds
            for literal in rule.body:
                opposite = _atom(literal) if literal.startswith("!") else "!" + literal
                fires &= support[literal] & ~support[opposite]
            support[rule.head] |= fires


def _dependencies(goal: str, graph: _Graph) -> set[str]:
    """Include inactive paths, since a new observation could activate one."""
    relevant = {goal}
    for atom, group in reversed(graph.items()):
        if atom in relevant:
            relevant.update(_atom(x) for rule in group for x in rule.body)
    return relevant


# A symbolic assignment is a pair of bitsets (required, forbidden). Each
# unresolved input has two adjacent bits, one for each possible resolution.
# Neither bit set means leave the original observation untouched.
_Cube = tuple[int, int]
_LIMIT = 64
_PAIR_BUDGET = 65_536


@dataclass(frozen=True, slots=True)
class _Cases:
    """A disjunction of cubes, possibly an under-approximation."""

    cubes: tuple[_Cube, ...]
    truncated: bool = False


_NEVER = _Cases(())
_ALWAYS = _Cases(((0, 0),))


def _reduce(cubes: Iterable[_Cube], truncated: bool) -> _Cases:
    """Drop impossible cases and those already covered by a weaker case."""
    unique = {(yes, no) for yes, no in cubes if not yes & no}
    if (0, 0) in unique:
        return _ALWAYS
    kept: list[_Cube] = []
    for yes, no in sorted(unique, key=lambda x: (x[0].bit_count(), x[1].bit_count(), x)):
        if any(y & yes == y and n & no == n for y, n in kept):
            continue
        if len(kept) == _LIMIT:
            truncated = True
            break
        kept.append((yes, no))
    return _Cases(tuple(kept), truncated)


@dataclass(frozen=True, slots=True)
class _Condition:
    """Track both outcomes explicitly. Never negate a truncated result."""

    hit: _Cases
    miss: _Cases

    def inverse(self) -> "_Condition":
        return _Condition(self.miss, self.hit)


class _Solver:
    """Compute sufficient resolutions for every rule firing and non-firing."""

    def __init__(self, inputs: _States, *, held: Set[str] = frozenset()):
        self.remaining = _PAIR_BUDGET
        self.bits: dict[str, int] = {}
        self.conditions: dict[str, _Condition] = {}
        for atom, state in sorted(inputs.items()):
            for literal in (atom, "!" + atom):
                if state in ("unknown", "conflict") and atom not in held:
                    i = len(self.bits)
                    bit = self.bits[literal] = 1 << i
                    # Requiring a sign excludes resolving to the other sign.
                    hit = _Cases(((bit, 1 << (i ^ 1)),))
                    miss = _Cases(((0, bit),))
                    self.conditions[literal] = _Condition(hit, miss)
                elif state == _wanted(literal):
                    self.conditions[literal] = _Condition(_ALWAYS, _NEVER)
                else:
                    self.conditions[literal] = _Condition(_NEVER, _ALWAYS)

    def _both(self, a: _Cases, b: _Cases) -> _Cases:
        if a == _NEVER or b == _NEVER:
            return _NEVER
        if a in (_ALWAYS, b):
            return b
        if b == _ALWAYS:
            return a
        count = len(a.cubes) * len(b.cubes)
        allowed = min(self.remaining, count)
        self.remaining -= allowed
        pairs = islice(product(a.cubes, b.cubes), allowed)
        return _reduce(
            ((x | y, m | n) for (x, m), (y, n) in pairs),
            a.truncated or b.truncated or count > allowed,
        )

    def _all(self, parts: Iterable[_Condition]) -> _Condition:
        hit, miss = _ALWAYS, _NEVER
        for part in parts:
            hit = self._both(hit, part.hit)
            miss = _reduce(
                chain(miss.cubes, part.miss.cubes),
                miss.truncated or part.miss.truncated,
            )
            if hit == _NEVER and miss == _ALWAYS:
                break
        return _Condition(hit, miss)

    def derive(self, atom: str, group: list[Rule]) -> tuple[_Condition, _Condition]:
        # A sign is usable iff at least one rule for it fires AND every
        # opposing rule misses. This also handles shared, nonmonotonic paths.
        misses: dict[str, list[_Condition]] = defaultdict(list)
        for rule in group:
            fires = self._all(self.conditions[x] for x in rule.body)
            misses[rule.head].append(fires.inverse())
        pos_absent = self._all(misses[atom])
        neg_absent = self._all(misses["!" + atom])
        self.conditions[atom] = self._all((pos_absent.inverse(), neg_absent))
        self.conditions["!" + atom] = self._all((neg_absent.inverse(), pos_absent))

        # Report raw support as well. A conflict has both signs present
        # even though neither can fire a downstream rule.
        return pos_absent.inverse(), neg_absent.inverse()

    def plans(self, cases: _Cases) -> list[list[str]]:
        # Every required bit excludes its opposite. Leaving all other inputs
        # unchanged satisfies every remaining prohibition in the same cube.
        kept: list[int] = []
        for yes, _ in cases.cubes:
            if not any(y & yes == y for y in kept):
                kept.append(yes)
        plans = [sorted(x for x, bit in self.bits.items() if yes & bit) for yes in kept]
        return sorted(plans, key=lambda plan: (len(plan), plan))


def _frontier(
    goal: str, states: _States, inputs: _States, graph: _Graph
) -> tuple[dict[str, list[list[str]]], dict[str, bool]]:
    relevant = _dependencies(goal, graph)
    solver = _Solver(inputs)
    for atom, group in graph.items():
        if atom in relevant:
            solver.derive(atom, group)

    plans: dict[str, list[list[str]]] = {}
    truncated = {}
    for side, literal in (("positive", goal), ("negative", "!" + goal)):
        expected = _wanted(literal)
        cases = _ALWAYS if states[goal] == expected else solver.conditions[literal].hit
        plans[side] = solver.plans(cases)
        truncated[side] = cases.truncated
        for plan in plans[side]:
            trial = inputs | {_atom(x): _wanted(x) for x in plan}
            if _propagate(trial, graph)[0][goal] != expected:
                raise RuntimeError("frontier failed verification")
    return plans, truncated


def _canonical_rules(policy: Policy) -> list[Rule]:
    # Policy identity ignores the declaration order and the order of each
    # conjunction. Canonicalize both before spending any search budget.
    return [
        Rule(rule.id, rule.head, tuple(sorted(rule.body)))
        for rule in sorted(policy.rules, key=lambda rule: rule.id)
    ]


def evaluate(policy: Policy, events: Iterable[Event], goal: str) -> dict:
    """Evaluate a validated snapshot. See docs/semantics.md for the contract."""
    rules = _canonical_rules(policy)
    graph = _graph(rules)
    sources = {name for names in policy.sources.values() for name in names}
    if not isinstance(goal, str) or (goal not in sources and goal not in graph):
        raise WireError(f"expected a declared, unsigned goal, got {goal!r}")

    snapshot = tuple(events)
    retracted = {event.value for event in snapshot if event.kind == "retract"}
    support: dict[str, list[str]] = defaultdict(list)
    for event in snapshot:
        if event.kind == "assert" and event.id not in retracted:
            support[event.value].append(event.id)
    inputs = {
        atom: _status(bool(support[atom]), bool(support["!" + atom])) for atom in sorted(sources)
    }
    states, fired = _propagate(inputs, graph)
    for rule in rules:
        if rule.id in fired:
            support[rule.head].append(rule.id)
    frontier, truncated = _frontier(goal, states, inputs, graph)
    return {
        "goal": goal,
        "status": states[goal],
        "nodes": {
            atom: {
                "status": states[atom],
                "positive": sorted(support[atom]),
                "negative": sorted(support["!" + atom]),
            }
            for atom in sorted(states)
        },
        "rules": [
            {
                "id": rule.id,
                "head": rule.head,
                "body": list(rule.body),
                "fired": rule.id in fired,
                "blocked_by": [x for x in rule.body if states[_atom(x)] != _wanted(x)],
            }
            for rule in rules
        ],
        "frontier": frontier,
        "frontier_truncated": truncated,
        "retracted": sorted(retracted),
    }
