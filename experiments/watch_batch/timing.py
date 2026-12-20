"""Compare strategies on identical warm views. No clocks influence the choice."""

from collections import defaultdict
from statistics import median
from time import perf_counter_ns

from premisewire import canonical

from . import METHODS, PLAN, check, prepare, read, verify_plan
from .routes import SCHEDULES

ROUNDS = 27


def _sweep(saved, end, expected):
    frame = end.update(saved.pin)
    target = end.pin
    times = defaultdict(list)
    for i in range(ROUNDS + 1):
        offset = i % len(METHODS)
        for method in METHODS[offset:] + METHODS[:offset]:
            start = perf_counter_ns()
            result = read(*saved.advance(frame, target=target, strategy=method))
            elapsed = perf_counter_ns() - start
            check(result, expected)
            del result
            if i:
                times[method].append(elapsed)
    return dict(
        selected=expected.plan["strategy"],
        samples_ns=dict(times),
        median_ns={name: median(samples) for name, samples in times.items()},
    )


def summarize(rows):
    """Separate losses from choosing a slower path and the cost of invoking auto."""
    totals = dict.fromkeys(METHODS, 0)
    chosen = best = 0
    losses = []
    for name, row in rows.items():
        costs = row["median_ns"]
        for method in METHODS:
            totals[method] += costs[method]
        selected = costs[row["selected"]]
        lower = min(costs["batch"], costs["incremental"])
        chosen += selected
        best += lower
        if selected > lower:
            losses.append(name)
    return dict(
        total_ns=totals,
        best_fixed_per_case_ns=best,
        chosen_fixed_ns=chosen,
        losses=losses,
        loss_count=len(losses),
        selection_loss_ns=chosen - best,
        auto_overhead_ns=totals["auto"] - chosen,
    )


def measure():
    verify_plan()
    prepared = {spec.name: prepare(spec) for spec in SCHEDULES}
    rows = {name: _sweep(*inputs) for name, inputs in prepared.items()}
    return dict(plan=PLAN, rounds=ROUNDS, cases=rows, summary=summarize(rows))


if __name__ == "__main__":
    print(canonical(measure()))
