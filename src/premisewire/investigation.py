"""Choose the next observation without treating hypothetical answers as evidence."""

from collections import defaultdict
from collections.abc import Iterable
from functools import cache

from .engine import (
    _atom,
    _canonical_rules,
    _dependencies,
    _Graph,
    _graph,
    _propagate,
    _propagate_masks,
    _Solver,
    _status,
    _wanted,
    evaluate,
)
from .model import Event, Policy, WireError
from .protocol import _Log

_EXACT_LIMIT = 7
_ANSWERS = ("unchanged", "supported", "refuted")
_Masks = dict[str, tuple[int, int, int]]


def _simulate(
    graph: _Graph, goal: str, inputs: dict[str, str], masks: _Masks, worlds: int
) -> tuple[int, int]:
    """Each input's three masks partition all worlds. Fixed inputs keep their state."""
    support: dict[str, int] = defaultdict(int)
    for atom, state in inputs.items():
        same, yes, no = masks.get(atom, (worlds, 0, 0))
        support[atom] = yes | (same if state in ("supported", "conflict") else 0)
        support["!" + atom] = no | (same if state in ("refuted", "conflict") else 0)
    _propagate_masks(graph, support, worlds)
    return support[goal], support["!" + goal]


def _outcomes(pair: tuple[int, int], start: int, stride: int) -> dict[str, str]:
    positive, negative = pair
    result = {}
    for index, answer in enumerate(_ANSWERS):
        bit = 1 << (start + index * stride)
        result[answer] = _status(bool(positive & bit), bool(negative & bit))
    return result


def _optimal(masks: _Masks, worlds: int, pair: tuple[int, int]) -> tuple[int, str | None]:
    """Minimize total questions over equiprobable assignments of available inputs.

    A remaining set of worlds is a subcube. Each dimension is either free
    or fixed to one of three answers. At most 4**n subproblems are reachable.
    """
    positive, negative = pair

    @cache
    def solve(remaining: int) -> tuple[int, str | None]:
        if (remaining & positive) in (0, remaining) and (remaining & negative) in (0, remaining):
            return 0, None
        best = None
        for atom, (same, yes, no) in masks.items():
            # Every free dimension still has all three answers.
            if not remaining & same or not remaining & yes:
                continue
            total = sum(solve(remaining & mask)[0] for mask in (same, yes, no))
            if best is None or total < best[0]:
                best = total, atom
        if best is None:
            raise RuntimeError("distinct outcomes without a free input")
        return remaining.bit_count() + best[0], best[1]

    try:
        return solve(worlds)
    finally:
        solve.cache_clear()


def _exact(graph, goal, inputs, candidates):
    # Number worlds in base three. Digit i is this question's answer.
    # Repeat a block of 'stride' ones followed by two zero blocks.
    count = 3 ** len(candidates)
    worlds = (1 << count) - 1
    masks = {}
    for i, atom in enumerate(candidates):
        stride = 3**i
        same = (worlds // ((1 << (3 * stride)) - 1)) * ((1 << stride) - 1)
        masks[atom] = same, same << stride, same << (2 * stride)
    pair = _simulate(graph, goal, inputs, masks, worlds)
    questions, atom = _optimal(masks, worlds, pair)
    cost = {"questions": questions, "worlds": count}
    if atom is None:
        return True, None, cost
    stride = 3 ** candidates.index(atom)
    immediate = _outcomes(pair, 0, stride)
    # A question need not change the goal in isolation. Find a smallest
    # simultaneous context in which its answer makes a concrete difference.
    witness = None
    for base in range(count):
        if base // stride % 3:
            continue
        outcomes = _outcomes(pair, base, stride)
        if len(set(outcomes.values())) == 1:
            continue
        given = []
        for i, name in enumerate(candidates):
            digit = base // (3**i) % 3
            if digit:
                given.append(name if digit == 1 else "!" + name)
        if witness is None or len(given) < len(witness["given"]):
            witness = {"given": sorted(given), "outcomes": outcomes}
            if not given:
                break
    if witness is None:
        raise RuntimeError("optimal question lacks a distinguishing context")
    return False, (atom, immediate, witness), cost


def _bounded(graph, goal, inputs, candidates, current):
    """Look for a change in either support bit, including a new conflict.

    Finding a short distinguishing context is cheaper than optimizing a
    decision tree. Retain the solver's case and pair limits. A missing
    witness only proves stability when the solver was exhaustive.
    """
    relevant = _dependencies(goal, graph)
    solver = _Solver(inputs, held=inputs.keys() - set(candidates))
    for name, group in graph.items():
        if name in relevant:
            presence = solver.derive(name, group)
            if name == goal:
                break
    else:
        # A direct input has at most one question and always takes the exact path.
        raise RuntimeError("expected a derived goal for bounded search")

    changes = [
        condition.miss if current[side] else condition.hit
        for side, condition in zip(("positive", "negative"), presence, strict=True)
    ]
    plans = [plan for cases in changes for plan in solver.plans(cases)]
    if not plans:
        complete = not any(cases.truncated for cases in changes)
        return (True if complete else None), None, None

    order = {atom: i for i, atom in enumerate(candidates)}
    plan = min(plans, key=lambda p: (len(p), min(order[_atom(x)] for x in p), p))
    plan.sort(key=lambda lit: order[_atom(lit)], reverse=True)

    def verdict(given):
        trial = inputs | {_atom(lit): _wanted(lit) for lit in given}
        return _propagate(trial, graph)[0][goal]

    # A truncated search can retain a nonminimal plan. Locate two neighboring
    # prefixes with different verdicts, even if the verdict changes repeatedly.
    lo, hi = 0, len(plan)
    if verdict(plan) == current["status"]:
        raise RuntimeError("change plan failed verification")
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if verdict(plan[:mid]) == current["status"]:
            lo = mid
        else:
            hi = mid
    atom = _atom(plan[lo])

    def compare(given):
        return {
            "unchanged": verdict(given),
            "supported": verdict([*given, atom]),
            "refuted": verdict([*given, "!" + atom]),
        }

    given = sorted(plan[:lo])
    witness = {"given": given, "outcomes": compare(given)}
    return False, (atom, compare([]), witness), None


def investigate(
    policy: Policy, events: Iterable[Event], goal: str, *, unavailable: Iterable[str] = ()
) -> dict:
    """Plan one question. Hold unavailable inputs fixed, then replan after real observations.

    A resolution of a disputed atom requires withdrawal of all opposing
    reports. Hypotheses do not change the history, even for a direct goal.
    """
    log = _Log(policy, events)
    current = evaluate(policy, log.by_id.values(), goal)
    return _plan(policy, current, log.digest(), unavailable)


def _plan(policy: Policy, current: dict, snapshot: str, unavailable: Iterable[str]) -> dict:
    """Reuse a validated evaluation and digest from the same snapshot in Studio."""
    goal = current["goal"]
    inputs = {name: current["nodes"][name]["status"] for v in policy.sources.values() for name in v}
    if isinstance(unavailable, (str, bytes, dict)) or not isinstance(unavailable, Iterable):
        raise WireError("unavailable must be a collection of distinct input names")
    held = set()
    for name in unavailable:
        if not isinstance(name, str) or name not in inputs or name in held:
            raise WireError("expected distinct declared inputs in unavailable")
        held.add(name)

    graph = _graph(_canonical_rules(policy))
    relevant = _dependencies(goal, graph)
    candidates = sorted(
        (name for name in relevant - held if inputs.get(name) in ("unknown", "conflict")),
        key=lambda name: (inputs[name] != "conflict", name),
    )
    exact = len(candidates) <= _EXACT_LIMIT
    if exact:
        stable, choice, cost = _exact(graph, goal, inputs, candidates)
    else:
        stable, choice, cost = _bounded(graph, goal, inputs, candidates, current["nodes"][goal])

    question = None
    if choice:
        atom, immediate, witness = choice
        node = current["nodes"][atom]
        # A single withdrawal resolves a conflict only when it removes the
        # last report on one side. Other reports keep their original IDs.
        withdrawals = []
        if node["status"] == "conflict":
            for sign, outcome in (("positive", "refuted"), ("negative", "supported")):
                if len(node[sign]) == 1 and immediate[outcome] != current["status"]:
                    withdrawals.extend(node[sign])
        question = {
            "atom": atom,
            "state": node["status"],
            "sources": sorted(agent for agent, names in policy.sources.items() if atom in names),
            "positive": node["positive"],
            "negative": node["negative"],
            "withdrawals": sorted(withdrawals),
            "outcomes": immediate,
            "witness": witness,
        }
    return {
        "goal": goal,
        "status": current["status"],
        "snapshot": snapshot,
        "hypothetical": True,
        "mode": "exact" if exact else "bounded",
        "stable": stable,
        "unresolved_count": len(candidates),
        "cost": cost,
        "question": question,
    }
