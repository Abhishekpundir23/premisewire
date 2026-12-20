"""Incrementally maintain receipt facts and verdicts at verified publication boundaries."""

from collections import defaultdict
from copy import copy
from dataclasses import dataclass, field

from ._watch_batch import MIN_PUBLICATIONS, Columns, Schedule
from .engine import _atom, _canonical_rules, _dependencies, _graph, _status, _wanted
from .journal import Journal, _check_pin
from .model import Event, Policy, WireError
from .protocol import _hash


class _Plan:
    """Index all paths to a watched goal, including rules that do not fire yet."""

    def __init__(self, policy: Policy, goals):
        graph = _graph(_canonical_rules(policy))
        inputs = {x for names in policy.sources.values() for x in names}
        if (
            not isinstance(goals, (tuple, list))
            or not 1 <= len(goals) <= 128
            or any(type(g) is not str or (g not in inputs and g not in graph) for g in goals)
            or len(set(goals)) != len(goals)
        ):
            raise WireError("expected 1–128 distinct declared unsigned goals")
        self.goals = tuple(sorted(goals))
        self.inputs = {}
        self.readers = defaultdict(set)
        needed = set()
        for goal in self.goals:
            ancestors = _dependencies(goal, graph)
            needed.update(ancestors)
            self.inputs[goal] = ancestors & inputs
            for atom in self.inputs[goal]:
                self.readers[atom].add(goal)

        # One bit per derived atom in topological order. Taking the lowest
        # pending bit settles all parents before their children, even for
        # a diamond or a group that changes several inputs together.
        self.heads = [(atom, rules) for atom, rules in graph.items() if atom in needed]
        self.schedule = Schedule(self.heads)
        self.downstream = dict.fromkeys(needed, 0)
        for i, (_, rules) in enumerate(self.heads):
            for rule in rules:
                for term in rule.body:
                    self.downstream[_atom(term)] |= 1 << i


class _State:
    def __init__(self, plan):
        self.status = dict.fromkeys(plan.downstream, "unknown")
        self.facts = {atom: {} for atom in plan.readers}
        self.counts = {sign + atom: 0 for atom in plan.readers for sign in ("", "!")}

    def fork(self):
        result = copy(self)
        result.status = self.status.copy()
        result.facts = self.facts.copy()
        result.counts = self.counts.copy()
        return result

    def observe(self, event, assertion, atom):
        key = assertion.id
        if event.kind == "assert":
            self.counts[assertion.value] += 1
            self.facts[atom][key] = _hash([key, assertion.value, assertion.evidence])
        else:
            self.counts[assertion.value] -= 1
            del self.facts[atom][key]

    def settle(self, plan, touched):
        pending = checked = 0
        for atom in touched:
            now = _status(bool(self.counts[atom]), bool(self.counts["!" + atom]))
            if self.status[atom] != now:
                self.status[atom] = now
                pending |= plan.downstream[atom]

        while pending:
            bit = pending & -pending
            pending ^= bit
            atom, rules = plan.heads[bit.bit_length() - 1]
            checked += len(rules)
            heads = {
                rule.head
                for rule in rules
                if all(self.status[_atom(x)] == _wanted(x) for x in rule.body)
            }
            now = _status(atom in heads, "!" + atom in heads)
            if self.status[atom] != now:
                self.status[atom] = now
                pending |= plan.downstream[atom]
        return checked


@dataclass
class _Visit:
    status: str
    seen: set[str] = field(default_factory=set)
    returned: bool = False
    evidence_only: bool = False

    def __post_init__(self):
        self.seen.add(self.status)

    def visit(self, status, kind):
        change = "evidence"
        if status != self.status:
            change = "verdict"
            self.returned |= status in self.seen
            self.seen.add(status)
            self.status = status
        elif kind == "commit":
            self.evidence_only = True
        return dict(status=status, change=change)

    def findings(self, complete):
        def finding(observed):
            return "yes" if observed else "no" if complete else "unknown"

        return dict(
            changed=finding(len(self.seen) > 1),
            returned=finding(self.returned),
            conflict=finding("conflict" in self.seen),
            evidence_only=finding(self.evidence_only),
        )


def _affected(plan, log, ids):
    goals = set()
    for key in ids:
        goals.update(plan.readers[_atom(log.by_id[key].value)])
    return goals


class Watch:
    """Immutable view of selected questions over one receiver's checked journal."""

    __slots__ = ("_journal", "_plan", "_state")

    def __init__(self, journal: Journal, goals: list[str] | tuple[str, ...]):
        if not isinstance(journal, Journal):
            raise WireError("expected a receiver journal")
        self._journal = journal
        log = journal._log
        plan = self._plan = _Plan(log.policy, goals)
        state = self._state = _State(plan)
        for key, event in log.by_id.items():
            if event.kind == "assert" and key not in log.retired:
                atom = _atom(event.value)
                if atom in plan.readers:
                    state.observe(event, event, atom)
        state.settle(plan, plan.readers)

    @property
    def journal(self) -> Journal:
        return self._journal

    @property
    def pin(self) -> str:
        return self._journal.pin

    @property
    def goals(self) -> tuple[str, ...]:
        return self._plan.goals

    def receipt(self, goal: str) -> dict:
        """Return a fresh standard receipt, covering active facts on all relevant paths."""
        if type(goal) is not str or goal not in self._plan.inputs:
            raise WireError("expected a watched goal")
        facts = {}
        for atom in self._plan.inputs[goal]:
            facts.update(self._state.facts[atom])
        return dict(
            format="premisewire/receipt/1",
            policy=self.journal._log.pid,
            goal=goal,
            status=self._state.status[goal],
            facts=dict(sorted(facts.items())),
        )

    def advance(
        self,
        data: bytes,
        *,
        target: str,
        cache: tuple[Event, ...] | list[Event] | None = None,
        strategy: str = "auto",
    ) -> tuple["Watch", dict]:
        """Check an update before computing any changes. A verified retry has zero steps."""
        journal = self.journal.apply(data, target=target, cache=cache)
        return self._advance(journal, strategy)

    def _check_extension(self, journal, target):
        _check_pin(target)
        if not isinstance(journal, Journal) or journal.pin != target:
            raise WireError("journal does not match the trusted target")
        position = len(self.journal._steps)
        if position > len(journal._steps) or self.pin != (
            journal._steps[position - 1].pin if position else journal._root
        ):
            raise WireError("journal does not extend the saved publication history")

    def plan(self, journal: Journal, *, target: str) -> dict:
        """Describe the automatic strategy before evaluating an already checked suffix."""
        self._check_extension(journal, target)
        return self._plan.schedule.describe(
            journal._steps[len(self.journal._steps) :], journal._log
        )

    def follow(
        self, journal: Journal, *, target: str, strategy: str = "auto"
    ) -> tuple["Watch", dict]:
        """Catch up from an already checked local journal with a separately trusted tip."""
        self._check_extension(journal, target)
        return self._advance(journal, strategy)

    @classmethod
    def replay(
        cls,
        journal: Journal,
        goals: list[str] | tuple[str, ...],
        *,
        target: str,
        since: str | None = None,
        strategy: str = "auto",
    ) -> tuple["Watch", dict]:
        """Recover the interval after a restart from an independently pinned local history."""
        _check_pin(target)
        if not isinstance(journal, Journal) or journal.pin != target:
            raise WireError("journal does not match the trusted target")
        prefix = journal._steps[: journal._position(since)]
        start = Journal(
            journal._log.policy,
            journal.receiver,
            (e for group in prefix for e in group.events),
            boundaries=[group.boundary() for group in prefix],
        )
        return cls(start, goals).follow(journal, target=target, strategy=strategy)

    def _advance(self, journal, strategy):
        if type(strategy) is not str or strategy not in ("auto", "incremental", "batch"):
            raise WireError("expected auto, incremental or batch strategy")
        plan = self._plan
        log = journal._log
        suffix = journal._steps[len(self.journal._steps) :]
        visits = {g: _Visit(self._state.status[g]) for g in self.goals}
        state = self._state.fork() if suffix else self._state
        if strategy == "auto" and len(suffix) >= MIN_PUBLICATIONS and plan.schedule.rules >= 8:
            strategy = plan.schedule.describe(suffix, log)["strategy"]
        columns = Columns(state, len(suffix)) if suffix and strategy == "batch" else None
        detached = set()
        steps = []
        net = set()
        hashed = rules = events = 0
        complete = True
        for position, group in enumerate(suffix, 1):
            touched = set()
            toggled = set()
            complete &= group.kind == "commit"
            events += len(group.events)
            for event in group.events:
                adding = event.kind == "assert"
                assertion = event if adding else log.by_id[event.value]
                atom = _atom(assertion.value)
                if atom not in plan.readers:
                    continue
                if atom not in detached:
                    state.facts[atom] = state.facts[atom].copy()
                    detached.add(atom)
                state.observe(event, assertion, atom)
                hashed += adding
                touched.add(atom)
                # An assertion withdrawn in this same publication is invisible.
                toggled.symmetric_difference_update((assertion.id,))

            net.symmetric_difference_update(toggled)
            affected = sorted(_affected(plan, log, toggled))
            if columns is None:
                rules += state.settle(plan, touched)
                changes = {
                    goal: visits[goal].visit(state.status[goal], group.kind) for goal in affected
                }
            else:
                columns.record(state, touched, position)
                # Keep only the affected keys until the columns are solved.
                changes = dict.fromkeys(affected)
            steps.append(dict(**group.boundary(), changes=changes))

        if columns is not None:
            rules = columns.solve(plan.schedule, state)
            for position, step in enumerate(steps, 1):
                for goal in step["changes"]:
                    status = columns.answer(goal, 1 << position)
                    step["changes"][goal] = visits[goal].visit(status, step["kind"])

        changed = _affected(plan, log, net)
        answers = {
            goal: dict(
                before=self._state.status[goal],
                after=state.status[goal],
                evidence_changed=goal in changed,
                findings=visit.findings(complete),
            )
            for goal, visit in visits.items()
        }
        report = dict(
            format="premisewire/watch/1",
            since=self.pin,
            target=journal.pin,
            events=events,
            complete=complete,
            steps=steps,
            answers=answers,
            work=dict(hashed=hashed, rules=rules),
        )
        if not suffix:
            return self, report
        result = copy(self)
        result._journal = journal
        result._state = state
        return result, report
