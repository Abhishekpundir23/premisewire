"""Compute the range of verdicts over uninspected readings, independent of guesses."""

from collections import defaultdict
from math import prod

from .engine import _atom, _dependencies, _Graph, _propagate_masks, _status

# Each state has two support bits. A conflict is the union of both signs.
_SIGNS = (1, 2)
_WORLD_LIMIT = 16_384
_Domains = dict[str, set[int]]


def _name(bits: int) -> str:
    return _status(bool(bits & 1), bool(bits & 2))


def _advance(counts: set[tuple[int, int]], reading: str) -> set[tuple[int, int]]:
    """Only the two active counts matter once explicit targets are reserved."""
    if reading == "yes":
        return {(p + 1, n) for p, n in counts}
    if reading == "no":
        return {(p, n + 1) for p, n in counts}
    if reading == "unresolved":
        # A free report may be unclear, add one assertion or withdraw one
        # active assertion from this writer on this atom. Never both.
        return {
            pair
            for p, n in counts
            for pair in ((p, n), (p + 1, n), (p, n + 1), (p - 1, n), (p, n - 1))
            if min(pair) >= 0
        }
    return counts


def domains(
    active: dict[str, str], reports: list[dict], choices: dict, reserved: set[str]
) -> _Domains:
    """Factor valid completions by (writer, atom), then union support across writers.

    A fixed withdrawal and its target cancel. Even a free intervening report
    cannot touch the reserved target in a valid completion. A free target
    itself must be a yes or no, so its removed sign has no other effect.
    """
    groups = defaultdict(lambda: {(0, 0)})
    for ref, literal in active.items():
        if ref not in reserved:
            writer = ref.split(":")[1]
            key = writer, _atom(literal)
            groups[key] = _advance(groups[key], "no" if literal.startswith("!") else "yes")
    for row in reports:
        rid = row["id"]
        if "report:" + rid not in reserved:
            key = rid.partition(":")[0], row["atom"]
            reading = choices[rid]["reading"] if rid in choices else "unresolved"
            groups[key] = _advance(groups[key], reading)

    by_atom: _Domains = {}
    for (_, atom), counts in groups.items():
        states = {int(p > 0) | (2 * (n > 0)) for p, n in counts}
        by_atom[atom] = {a | b for a in by_atom.get(atom, {0}) for b in states}
    return by_atom


def _exact(graph: _Graph, goal: str, inputs: _Domains, count: int) -> tuple[set[int], dict]:
    """One bit per combination of attainable input states, in mixed radix."""
    worlds = (1 << count) - 1
    support = defaultdict(int)
    stride = 1
    dimensions = {}
    for atom, values in sorted(inputs.items()):
        size = len(values)
        first = worlds
        if size > 1:
            first = (worlds // ((1 << (stride * size)) - 1)) * ((1 << stride) - 1)
            dimensions[atom] = first, stride, size
        for i, value in enumerate(sorted(values)):
            mask = first << (i * stride)
            if value & 1:
                support[atom] |= mask
            if value & 2:
                support["!" + atom] |= mask
        stride *= size

    _propagate_masks(graph, support, worlds)
    pos, neg = support[goal], support["!" + goal]
    outcomes = {
        state
        for state in range(4)
        if worlds & (pos if state & 1 else ~pos) & (neg if state & 2 else ~neg)
    }
    # For each atom, count contexts of the other inputs in which varying
    # this one can change either verdict bit. Normalize to the same scale.
    influence = {}
    for atom, (first, step, size) in dimensions.items():
        changed = 0
        for i in range(1, size):
            shift = i * step
            changed |= (pos ^ (pos >> shift)) | (neg ^ (neg >> shift))
        influence[atom] = (changed & first).bit_count() * size
    return outcomes, influence


def _bounds(graph: _Graph, goal: str, inputs: _Domains) -> set[int]:
    """Propagate necessary and possible support. Never assume independence here."""
    must, may = set(), set()
    for atom, values in inputs.items():
        for bit, literal in zip(_SIGNS, (atom, "!" + atom), strict=True):
            if all(v & bit for v in values):
                must.add(literal)
            if any(v & bit for v in values):
                may.add(literal)
    for group in graph.values():
        for rule in group:
            certain = possible = True
            for literal in rule.body:
                other = literal[1:] if literal.startswith("!") else "!" + literal
                certain &= literal in must and other not in may
                possible &= literal in may and other not in must
            if certain:
                must.add(rule.head)
            if possible:
                may.add(rule.head)
    return {
        state
        for state in range(4)
        if all(
            (literal in may if state & bit else literal not in must)
            for bit, literal in zip(_SIGNS, (goal, "!" + goal), strict=True)
        )
    }


def solve(graph: _Graph, goal: str, inputs: _Domains) -> tuple[str, list[str], dict]:
    relevant = _dependencies(goal, graph)
    inputs = {a: states for a, states in inputs.items() if a in relevant}
    count = prod(map(len, inputs.values()))
    if count <= _WORLD_LIMIT:
        values, scores = _exact(graph, goal, inputs, count)
        mode = "exact"
    else:
        values = _bounds(graph, goal, inputs)
        scores = {a: 1 for a, states in inputs.items() if len(states) > 1}
        mode = "bounded"
    return mode, [_name(v) for v in sorted(values)], scores
