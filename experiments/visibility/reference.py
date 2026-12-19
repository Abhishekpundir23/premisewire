"""An application log using the separate recursive dictionary interpreter.

Messages are trusted and their report IDs are stable in each fixture. The application
stores the goal verdict and IDs of active reports after each transaction.
"""

from itertools import combinations, pairwise

from premisewire import digest, receipt

from ..changes.oracle import windows
from ..transfer.checkers import conventional


def partitions(path):
    """Each of n-1 spaces between consecutive messages is a possible commit."""
    for mask in range(1 << (len(path) - 1)):
        cuts = [0, *(i for i in range(1, len(path)) if mask & (1 << (i - 1))), len(path)]
        yield tuple(path[a:b] for a, b in pairwise(cuts))


def pairs(path):
    return tuple(path[i : i + 2] for i in range(0, len(path), 2))


def boundaries(groups, lost=None):
    """Losing a boundary joins the groups on either side into one gap."""
    if lost is not None and not 0 < lost < len(groups):
        raise ValueError("loss must be between two commits")
    result = []
    for i, group in enumerate(groups):
        ids = [e.id for e in group]
        if i == lost:
            result[-1]["kind"] = "gap"
            result[-1]["events"].extend(ids)
        else:
            result.append(dict(kind="commit", events=ids))
    return result


def _record(policy, goal, events):
    # All inputs of each fixed transfer policy feed this case's main goal.
    active, rows, labels = {}, [], []
    for event in events:
        ref = None
        if event.kind == "assert":
            atom = event.value.removeprefix("!")
            label = "no" if event.value.startswith("!") else "yes"
            active[event.id] = atom
        else:
            label, ref = "withdraw", event.value
            atom = active.pop(ref)
        rows.append(dict(id=event.id, atom=atom, ref=ref))
        labels.append(label)
    status = conventional(policy, rows, labels, goal)
    return dict(status=status, facts=sorted(active))


def findings(log, lost=None):
    states = [row["status"] for row in log]
    signals = dict(
        changed=len(set(states)) > 1,
        returned=any(a == c != b for a, b, c in combinations(states, 3)),
        conflict="conflict" in states,
        evidence_only=any(
            i != lost and _change(a, b) == "evidence" for i, (a, b) in enumerate(pairwise(log), 1)
        ),
    )
    other = "no" if lost is None else "unknown"
    return {key: "yes" if hit else other for key, hit in signals.items()}


def _change(a, b):
    if a["status"] != b["status"]:
        return "verdict"
    return "none" if a["facts"] == b["facts"] else "evidence"


def application(policy, goal, start, groups):
    """Raw comparison, with neither hashing nor hypothetical orders."""
    events = start
    log = [_record(policy, goal, start)]
    for group in groups:
        events += group
        log.append(_record(policy, goal, events))
    return log, findings(log)


class Reference:
    """Every reachable position, independent of the reporting algorithm."""

    def __init__(self, case):
        self.name, self.policy, events, self.goal, final = case
        self.events = {e.id: e for e in events}
        self.rows = {}
        self.snapshots = {}
        self.windows = list(windows(events))
        for prefix in [*(s for s, _ in self.windows), events]:
            ids = frozenset(e.id for e in prefix)
            record = _record(self.policy, self.goal, prefix)
            check = receipt(self.policy, prefix, self.goal)
            if check["status"] != record["status"] or sorted(check["facts"]) != record["facts"]:
                raise ValueError("application and receipt differ")
            self.rows[ids] = record
            self.snapshots[ids] = digest(self.policy, prefix)
        if self.rows[frozenset(self.events)]["status"] != final:
            raise ValueError("wrong ending")

    def report(self, start, bounds):
        # Strict set inclusion enumerates the positions between two snapshots
        # without imposing any ordering on different writers in the group.
        opening = seen = frozenset(e.id for e in start)
        log = [self.rows[seen]]
        steps = []
        lost = None
        for i, item in enumerate(bounds, 1):
            if item["kind"] == "gap":
                if lost is not None:
                    raise ValueError("study expects at most one gap")
                lost = i
            keys = item["events"]
            end = seen.union(keys)
            middle = {row["status"] for ids, row in self.rows.items() if seen < ids < end}
            steps.append(
                dict(
                    events=sorted(keys, key=lambda k: (self.events[k].agent, self.events[k].seq)),
                    kind=item["kind"],
                    snapshot=self.snapshots[end],
                    status=self.rows[end]["status"],
                    change=_change(self.rows[seen], self.rows[end]),
                    interior=sorted(middle),
                )
            )
            seen = end
            log.append(self.rows[seen])
        if seen != self.events.keys():
            raise ValueError("incomplete delivery")
        return dict(
            format="premisewire/visibility/1",
            before_snapshot=self.snapshots[opening],
            after_snapshot=self.snapshots[seen],
            goal=self.goal,
            before=log[0]["status"],
            after=log[-1]["status"],
            events=len(seen) - len(opening),
            complete=lost is None,
            evidence_changed=log[0]["facts"] != log[-1]["facts"],
            steps=steps,
            findings=findings(log, lost),
        ), log
