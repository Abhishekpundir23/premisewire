"""Evaluate multiple verified publication endpoints in parallel, one bit per state."""

from collections import defaultdict

from .engine import _atom, _propagate_masks, _status

MIN_PUBLICATIONS = 8


class Schedule:
    """Estimate the possible downstream work without evaluating an answer."""

    def __init__(self, heads):
        self.graph = dict(heads)
        self.parents = {
            atom: {_atom(term) for rule in rules for term in rule.body} for atom, rules in heads
        }
        # Assign a unique bit to every relevant rule. All rules for the same
        # head must be reconsidered together, even those with the opposite sign.
        self.rules = 0
        self.impact = {}
        for atom, rules in reversed(heads):
            own = ((1 << len(rules)) - 1) << self.rules
            self.rules += len(rules)
            reachable = own | self.impact.get(atom, 0)
            for parent in self.parents[atom]:
                self.impact[parent] = self.impact.get(parent, 0) | reachable

    def describe(self, suffix, log):
        n = len(suffix)
        possible = 0
        for group in suffix:
            touched = 0
            for event in group.events:
                fact = event if event.kind == "assert" else log.by_id[event.value]
                touched |= self.impact.get(_atom(fact.value), 0)
            possible += touched.bit_count()
        batch = n >= MIN_PUBLICATIONS and possible >= max(8 * n, 4 * self.rules)
        return dict(
            strategy="batch" if batch else "incremental",
            publications=n,
            rules=self.rules,
            potential=possible,
        )


class Columns:
    """Bit zero is the opening. Bit i is the state after publication i."""

    def __init__(self, state, size):
        self.last = 1 << size
        self.worlds = (self.last << 1) - 1
        self.support = defaultdict(int)
        for term, count in state.counts.items():
            if count:
                self.support[term] = self.worlds

    def record(self, state, touched, position):
        # Carry each new input forward to the end. A subsequent change to
        # the same sign overwrites only its own suffix. No intermediate
        # message inside an atomic commit or gap becomes an observation.
        earlier = (1 << position) - 1
        for atom in touched:
            for term in (atom, "!" + atom):
                if state.counts[term]:
                    self.support[term] |= self.worlds ^ earlier
                else:
                    self.support[term] &= earlier

    def answer(self, goal, bit):
        return _status(bool(self.support[goal] & bit), bool(self.support["!" + goal] & bit))

    def solve(self, schedule, state):
        support = self.support
        _propagate_masks(schedule.graph, support, self.worlds)
        # Reconstruct the original logical work counter. Each head is
        # scheduled once at every boundary where any direct parent changes
        # its four-state verdict. Both signs matter, including conflicts.
        changes = {}
        for atom in state.status:
            yes, no = support[atom], support["!" + atom]
            changes[atom] = ((yes ^ (yes >> 1)) | (no ^ (no >> 1))) & (self.last - 1)
            state.status[atom] = self.answer(atom, self.last)
        checks = 0
        for atom, parents in schedule.parents.items():
            boundaries = 0
            for parent in parents:
                boundaries |= changes[parent]
            checks += len(schedule.graph[atom]) * boundaries.bit_count()
        return checks
