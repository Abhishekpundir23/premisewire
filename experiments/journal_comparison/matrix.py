"""Cross every distinct QA history with every release history, in both directions."""

from collections import Counter
from hashlib import sha256
from itertools import product

from premisewire import canonical

from ..journal.schedules import require
from . import AXES, exchange, peers, references
from .cases import baseline, cases


def orders(samples):
    """Deduplicate each desk by pin, preserving first occurrence in the fixture list."""
    qa, release = {}, {}
    for case in samples:
        qa.setdefault(case.left.pin, case.left)
        release.setdefault(case.right.pin, case.right)
    for a, b in product(qa.values(), release.values()):
        yield a, b
        yield b, a


def matrix():
    samples = list(cases())
    policy, goal = samples[0].policy, samples[0].goal
    require(
        all(c.policy == policy and c.goal == goal for c in samples),
        "expected one release policy and goal",
    )
    qa = len({c.left.pin for c in samples})
    release = len({c.right.pin for c in samples})
    require((qa, release) == (20, 20), "changed matrix inputs")
    totals = Counter()
    outcomes = {axis: Counter() for axis in AXES}
    digest = sha256()
    batch = []
    for left, right in orders(samples):
        expected = baseline(left, right)
        row, report = exchange(policy, left, right, goal, faults=False)
        require(
            canonical({k: report[k] for k in expected}) == canonical(expected),
            "release application disagreed",
        )
        for key in AXES:
            outcomes[key][expected[key]["result"]] += 1
        totals.update(
            comparisons=1,
            equal_receipts=report["left"]["receipt"] == report["right"]["receipt"],
            with_gap=bool(report["left"]["gaps"] or report["right"]["gaps"]),
            pin_refusals=2,
            events=len(left.events) + len(right.events),
            references=sum(map(len, references(report).values())),
            packet_bytes=len(row["packet"].encode()),
        )
        digest.update(row["packet"].encode() + b"\n")
        batch.append(row)
        if len(batch) == 100:
            peers(batch)
            batch = []
    if batch:
        peers(batch)
    require(totals["comparisons"] == 2 * qa * release, "missing comparisons")
    return dict(qa=qa, release=release, **totals, outcomes=outcomes, digest=digest.hexdigest())


if __name__ == "__main__":
    print(canonical(matrix()))
