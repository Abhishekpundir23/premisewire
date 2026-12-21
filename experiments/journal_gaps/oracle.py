"""Direct release application with unrestricted publication choices on tiny fixtures."""

from collections import defaultdict
from itertools import chain, combinations_with_replacement, product

from ..journal_comparison.cases import _decision


def _assign(events):
    """All possible nonempty save numbers for every writer, with ties."""
    writers = defaultdict(list)
    for event in events:
        writers[event.agent].append(event)
    for count in range(1, len(events) + 1):
        choices = [combinations_with_replacement(range(count), len(w)) for w in writers.values()]
        for assignments in product(*choices):
            groups = [[] for _ in range(count)]
            for records, slots in zip(writers.values(), assignments, strict=True):
                for event, number in zip(records, slots, strict=True):
                    groups[number].append(event)
            if all(groups):
                yield groups


def _possibilities(journal):
    by_id = {e.id: e for e in journal.events}
    choices = []
    for group in journal.boundaries:
        records = [by_id[key] for key in group["events"]]
        choices.append(_assign(records) if group["kind"] == "gap" else [[records]])
    for assignment in product(*choices):
        yield tuple(chain.from_iterable(assignment))


def _replay(groups):
    active = {}
    evidence, verdict = [frozenset()], ["unknown"]
    for group in groups:
        for event in group:
            if event.kind == "retract":
                del active[event.value]
            else:
                active[event.id] = (event.value, event.evidence)
        # Only the monitor's heartbeat is outside this application's release rules.
        facts = {k: v for k, v in active.items() if v[0].removeprefix("!") != "heartbeat"}
        state = frozenset(facts.items())
        if state != evidence[-1]:
            evidence.append(state)
        decision = _decision(facts)
        if decision != verdict[-1]:
            verdict.append(decision)
    return tuple(evidence), tuple(verdict)


class Worlds:
    """Replay all completions first. Project IDs separately to audit the reader's budget."""

    def __init__(self, journal):
        self.raw = 0
        self.evidence, self.verdict = set(), set()
        projected = set()
        for groups in _possibilities(journal):
            self.raw += 1
            evidence, verdict = _replay(groups)
            self.evidence.add(evidence)
            self.verdict.add(verdict)
            relevant = [tuple(e.id for e in g if e.agent != "monitor") for g in groups]
            projected.add(tuple(g for g in relevant if g))
        self.schedules = len(projected)


def comparison(left, right):
    """Tally every pair of distinct traces without capping even the oversized cases."""
    matches = sum(a == b for a, b in product(left, right))
    result = "uncertain"
    if not matches:
        result = "different"
    elif matches == len(left) * len(right):
        result = "same"
    return dict(left=len(left), right=len(right), shared=matches, result=result)
