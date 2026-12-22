"""Specialized baseline for trusted, complete, monotone single-attempt inputs only."""

import argparse
import json
from functools import cache
from itertools import pairwise
from math import comb, prod
from pathlib import Path

DECISIVE = {"success", "failure", "timed_out"}


@cache
def schedules(n):
    """Choose which results become visible first. Then schedule the remainder."""
    return sum(comb(n, k) * schedules(n - k) for k in range(1, n + 1)) if n else 1


def history(records):
    # Every new outcome adds one permanent job fact in this policy.
    return {
        frozenset(
            (name, job["id"], job["conclusion"])
            for name, job in capture["jobs"].items()
            if job["conclusion"] in DECISIVE
        )
        for capture in records
    }


def verdict(records):
    jobs = records[-1]["jobs"].values()
    if any(j["conclusion"] in ("failure", "timed_out") for j in jobs):
        return "refuted"
    return "supported" if all(j["conclusion"] == "success" for j in jobs) else "unknown"


def ways(cuts):
    ordered = sorted(cuts, key=len)
    if any(not a < b for a, b in pairwise(ordered)):
        return 0
    return prod(schedules(len(b - a)) for a, b in pairwise(ordered))


def compare(left, right, *, left_commits=False, right_commits=False):
    a, b = history(left), history(right)
    x = 1 if left_commits else ways(a)
    y = 1 if right_commits else ways(b)
    # Any shared history must pass through every recorded set, in order.
    if (
        max(a, key=len) != max(b, key=len)
        or (left_commits and not b <= a)
        or (right_commits and not a <= b)
    ):
        shared = 0
    else:
        shared = 1 if left_commits or right_commits else ways(a | b)
    evidence = "different" if not shared else "same" if x == y == 1 else "uncertain"
    # With no withdrawals the only possible transition is unknown to the closing verdict.
    status = "same" if verdict(left) == verdict(right) else "different"
    return dict(verdict=status, evidence=evidence, left=x, right=y, shared=shared)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for side in ("left", "right"):
        parser.add_argument("--" + side, nargs="+", type=Path, required=True)
        parser.add_argument("--" + side + "-commits", action="store_true")
    options = vars(parser.parse_args())
    for key in ("left", "right"):
        options[key] = [json.loads(f.read_bytes()) for f in options[key]]
    print(json.dumps(compare(**options), sort_keys=True))
