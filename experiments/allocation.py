"""Compare the trial allocator with an independent subset-size calculation.

Each integer partition is a possible multiset of eligible case counts per
run in one split. Use one reproducible labeling of each shape, without
asserting that every permutation of workflow run IDs has been tested.
"""

from premisewire import canonical
from premisewire.pilot import MAX_CASES
from premisewire.trial import _order


def _partitions(n, low=1):
    if n == 0:
        yield ()
    for part in range(low, n + 1):
        for rest in _partitions(n - part, part):
            yield (part, *rest)


def _minimum(weights):
    """Bit j is set in possible[k] if some k runs contain j cases."""
    take = len(weights) // 2
    possible = [1] + [0] * take
    for weight in weights:
        for k in range(take, 0, -1):
            possible[k] |= possible[k - 1] << weight
    n = sum(weights)
    return min(abs(n - 2 * j) for j in range(n + 1) if possible[take] & (1 << j))


def check(limit=MAX_CASES):
    counts = dict(shapes=0, balanced=0, gap_one=0, larger_gap=0)
    for n in range(1, limit + 1):
        for weights in _partitions(n):
            groups = {i: range(w) for i, w in enumerate(weights, 1)}
            order = list(_order(groups, "example/review", 42, "development"))
            if sorted(run for run, _ in order) != list(groups):
                raise ValueError(f"run coverage changed for {weights}")
            if any(side != i % 2 for i, (_, side) in enumerate(order)):
                raise ValueError(f"method order changed for {weights}")
            difference = abs(sum(len(groups[run]) * (1 if side else -1) for run, side in order))
            if difference != _minimum(weights):
                raise ValueError(f"suboptimal balance for {weights}")
            counts["shapes"] += 1
            counts[("balanced", "gap_one", "larger_gap")[min(difference, 2)]] += 1
    return dict(case_limit=limit, **counts)


if __name__ == "__main__":
    print(canonical(check()))
