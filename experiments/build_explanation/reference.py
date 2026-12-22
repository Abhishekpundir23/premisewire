"""Check the meaning of a proposed explanation by filtering explicit save histories."""

from collections import Counter
from functools import cache
from itertools import combinations
from math import comb

from premisewire import canonical

from ..build_review.direct import compare, schedules
from ..journal.schedules import require

SIDES = ("left", "right")
ANSWERS = ("before", "together", "after")


def first_seen(records):
    at = {}
    for poll, record in enumerate(records, 1):
        for job, key in enumerate(sorted(record["jobs"]), 1):
            if record["jobs"][key]["conclusion"] in ("success", "failure", "timed_out"):
                at.setdefault(job, poll)
    return at


@cache
def _orders(jobs):
    """Choose the first nonempty batch and then all possible continuations."""
    if not jobs:
        return {()}
    return {
        (batch, *rest)
        for n in range(1, len(jobs) + 1)
        for batch in combinations(sorted(jobs), n)
        for rest in _orders(jobs.difference(batch))
    }


def allowed(at, mode):
    """Every intermediate snapshot must appear as a prefix of the complete order."""
    jobs = frozenset(at)
    require(len(jobs) <= 6, "enumeration limit")
    observed = {frozenset(j for j in jobs if at[j] <= step) for step in at.values()}
    valid = set()
    for order in _orders(jobs):
        active = frozenset()
        prefixes = set()
        for batch in order:
            active = active.union(batch)
            prefixes.add(active)
        if observed <= prefixes and (mode == "snapshots" or observed == prefixes):
            valid.add(order)
    require(valid, "no compatible orders")
    return valid


def relation(order, i, j):
    for batch in order:
        if i in batch:
            return "together" if j in batch else "before"
        if j in batch:
            return "after"
    raise ValueError("missing decisive job")


def _conflict(at, options):
    def reason(kind, *jobs):
        return dict(
            kind=kind,
            jobs=list(jobs),
            left=[at[0].get(j) for j in jobs],
            right=[at[1].get(j) for j in jobs],
        )

    missing = at[0].keys() ^ at[1].keys()
    if missing:
        return reason("missing", min(missing))
    for i, j in combinations(sorted(at[0]), 2):
        a, b = ({relation(order, i, j) for order in side} for side in options)
        if a.isdisjoint(b):
            return reason("tie" if "together" in a | b else "order", i, j)
    raise ValueError("disagreement lacks a witness")


def _counts(left, right, shared):
    result = "different" if shared == 0 else "same" if left == right == 1 else "uncertain"
    return dict(left=left, right=right, shared=shared, evidence=result)


def _branches(options, side, i, j):
    result = {}
    for answer in ANSWERS:
        filtered = list(options)
        filtered[side] = {order for order in options[side] if relation(order, i, j) == answer}
        left, right = filtered
        require(left and right, "question asks about an already known relation")
        result[answer] = _counts(len(left), len(right), len(left & right))
    return result


def settled(branches):
    return sum(branch["evidence"] != "uncertain" for branch in branches.values())


def _alternatives(options, jobs):
    """The first-pair baseline plus two exploratory checks added after the study."""
    first = known = None
    best = 0
    for i, j in combinations(sorted(jobs), 2):
        free = [
            side
            for side, orders in enumerate(options)
            if len({relation(order, i, j) for order in orders}) > 1
        ]
        for side in free:
            branches = _branches(options, side, i, j)
            if first is None:
                first = branches
            if known is None and len(free) == 1:
                known = branches
            best = max(best, settled(branches))
    require(first, "no unresolved pair")
    return first, known or first, best


@cache
def first_batch(n):
    """Classify first batches by whether they contain each of two distinguished jobs."""
    counts = Counter()
    for k in range(n - 1):
        # k other jobs are included in this first save.
        choices = comb(n - 2, k)
        counts["together"] += choices * schedules(n - 2 - k)
        counts["before"] += choices * schedules(n - 1 - k)
        counts["after"] += choices * schedules(n - 1 - k)
        if k:
            # Neither specified job was included. Their order is still open.
            for key, value in first_batch(n - k).items():
                counts[key] += choices * value
    return counts


def _large(report, at, modes):
    # One known atomic save against two endpoint polls. Each possible pair
    # on the right has the same answer counts by symmetry.
    jobs = list(range(1, 17))
    require(
        modes == ["commits", "snapshots"] and at[0] == at[1] == dict.fromkeys(jobs, 2),
        "unexpected wide control",
    )
    require(
        report["question"] == dict(side="right", jobs=[1, 2], interval=[1, 2]),
        "wrong wide question",
    )
    require(
        report["examples"] == dict(matching=[jobs], alternative=[[1], jobs[1:]]),
        "wrong wide examples",
    )
    branches = {
        key: _counts(1, val, int(key == "together")) for key, val in first_batch(16).items()
    }
    require(report["outcomes"] == branches, "wrong wide branches")
    return branches, branches, branches, settled(branches)


def check(report, a, b):
    """Check the proposed question and return its branches and the comparison choices."""
    modes = [a["mode"], b["mode"]]
    left, right = a["captures"], b["captures"]
    expected = compare(
        left, right, left_commits=modes[0] == "commits", right_commits=modes[1] == "commits"
    )
    require(canonical(report["exact"]) == canonical(expected), "direct count")
    at = [first_seen(left), first_seen(right)]
    if max(map(len, at)) > 6:
        require(report["reason"] is None, "unexpected conflict")
        return _large(report, at, modes)

    options = [allowed(x, mode) for x, mode in zip(at, modes, strict=True)]
    common = options[0] & options[1]
    truth = _counts(len(options[0]), len(options[1]), len(common))
    require(dict(truth, verdict=expected["verdict"]) == expected, "explicit count")
    reason = None if common else _conflict(at, options)
    require(canonical(report["reason"]) == canonical(reason), "incorrect reason")
    if truth["evidence"] != "uncertain":
        for key in ("question", "examples", "outcomes"):
            require(report[key] is None, "unnecessary follow-up")
        return None

    question = report["question"]
    side = SIDES.index(question["side"])
    i, j = question["jobs"]
    last = at[side][i]
    require(at[side][j] == last and question["interval"] == [last - 1, last], "wrong interval")
    matching, alternative = (
        tuple(map(tuple, report["examples"][k])) for k in ("matching", "alternative")
    )
    require(matching in common and alternative in options[side], "impossible witness")
    require(relation(matching, i, j) != relation(alternative, i, j), "unrelated question")
    actual = _branches(options, side, i, j)
    require(canonical(actual) == canonical(report["outcomes"]), "incorrect remaining schedules")
    return actual, *_alternatives(options, at[0])
