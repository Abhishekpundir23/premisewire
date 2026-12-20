"""Answer keys from a dictionary interpreter, full receipts and visibility replay."""

from itertools import pairwise

from premisewire import Journal, receipt

from ..journal.schedules import RECEIVER, require
from ..visibility.reference import _change, _record, boundaries, findings


def atoms(policy):
    inputs = {value for names in policy.sources.values() for value in names}
    return inputs | {r.head.removeprefix("!") for r in policy.rules}


def _ancestors(policy, goal):
    reached = {goal}
    while True:
        prior = len(reached)
        for rule in policy.rules:
            if rule.head.removeprefix("!") in reached:
                reached.update(x.removeprefix("!") for x in rule.body)
        if len(reached) == prior:
            return reached


class Reference:
    """Only groupings of the same fixture order are used, so lengths identify positions."""

    def __init__(self, policy, events, goals):
        self.policy = policy
        self.events = events
        self.goals = tuple(sorted(goals))
        self.dependencies = {g: _ancestors(policy, g) for g in goals}
        self.needed = set.union(*self.dependencies.values())
        self.rules = [r for r in policy.rules if r.head.removeprefix("!") in self.needed]
        self.assertions = {e.id: e.value.removeprefix("!") for e in events if e.kind == "assert"}
        self.rows = {}
        self.receipts = {}

    def position(self, n):
        if n not in self.rows:
            events = self.events[:n]
            rows = {g: _record(self.policy, g, events) for g in self.needed}
            self.receipts[n] = {g: receipt(self.policy, events, g) for g in self.goals}
            for g, expected in self.receipts[n].items():
                # The dictionary interpreter returns every active ID. A goal's
                # receipt includes only inputs on some path to that goal.
                ids = [i for i in rows[g]["facts"] if self.assertions[i] in self.dependencies[g]]
                rows[g]["facts"] = ids
                require(rows[g]["status"] == expected["status"], "wrong verdict")
                require(ids == sorted(expected["facts"]), "wrong active facts")
            self.rows[n] = rows
        return self.rows[n]

    def work(self, start, records):
        """Count rules of heads with at least one changed direct input at a boundary."""
        hashed = sum(self.assertions.get(e.id) in self.needed for e in self.events[start:])
        rules = 0
        for left, right in pairwise(records):
            changed = {name for name in left if left[name]["status"] != right[name]["status"]}
            heads = {
                r.head.removeprefix("!")
                for r in self.rules
                if any(x.removeprefix("!") in changed for x in r.body)
            }
            rules += sum(r.head.removeprefix("!") in heads for r in self.rules)
        return dict(hashed=hashed, rules=rules)

    def expected(self, start, end, lost):
        suffix = end.boundaries[len(start.boundaries) :]
        steps = [dict(row, changes={}) for row in suffix]
        n = len(start.events)
        records = [self.position(n)]
        for step in steps:
            n += len(step["events"])
            records.append(self.position(n))
        answers = {}
        for g in self.goals:
            log = [rows[g] for rows in records]
            answers[g] = dict(
                before=log[0]["status"],
                after=log[-1]["status"],
                evidence_changed=log[0]["facts"] != log[-1]["facts"],
                findings=findings(log, lost),
            )
            full = end.visibility(g, since=start.pin)
            require(all(full[k] == v for k, v in answers[g].items()), "replay findings differ")
            for step, check, (a, b) in zip(steps, full["steps"], pairwise(log), strict=True):
                change = _change(a, b)
                require((check["change"], check["status"]) == (change, b["status"]), "wrong step")
                if change != "none":
                    step["changes"][g] = dict(change=change, status=b["status"])
        return dict(
            format="premisewire/watch/1",
            since=start.pin,
            target=end.pin,
            events=n - len(start.events),
            complete=lost is None,
            steps=steps,
            answers=answers,
            work=self.work(len(start.events), records),
        )

    def journals(self, groups, cut, lost=None):
        prefix = boundaries(groups[:cut])
        start = sum(map(len, groups[:cut]))
        first = Journal(self.policy, RECEIVER, self.events[:start], boundaries=prefix)
        full = prefix + boundaries(groups[cut:], lost=lost)
        last = Journal(self.policy, RECEIVER, self.events, boundaries=full)
        return first, last
