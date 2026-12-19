"""Time paired decision queries in memory. Preparation and comparisons are outside the clock."""

from collections import Counter
from functools import partial
from statistics import median
from time import perf_counter_ns

from premisewire import canonical, trace_changes, trace_visibility, verify_visibility

from ..changes.scenarios import cases
from .reference import Reference, application, boundaries, pairs

METHODS = ("application", "messages", "visibility", "verify")


def _plan(ref, start, path):
    before = (ref.policy, start)
    after = (ref.policy, tuple(ref.events.values()))
    goal = ref.goal
    groups = pairs(path)
    bounds = boundaries(groups)
    expected, log = ref.report(start, bounds)
    single, _ = ref.report(start, boundaries([(e,) for e in path]))
    calls = dict(
        application=partial(application, ref.policy, goal, start, groups),
        messages=partial(trace_changes, before, after, goal, order=[e.id for e in path]),
        visibility=partial(trace_visibility, before, after, goal, boundaries=bounds),
        verify=partial(verify_visibility, before, after, goal, expected, boundaries=bounds),
    )
    return calls, expected, log, single


def _sweep(plans, rotation):
    elapsed = Counter()
    for i, (calls, expected, log, single) in enumerate(plans):
        offset = (i + rotation) % len(METHODS)
        outputs = {}
        for method in METHODS[offset:] + METHODS[:offset]:
            query = calls[method]
            start = perf_counter_ns()
            result = query()
            elapsed[method] += perf_counter_ns() - start
            outputs[method] = result
            del result
        if outputs["application"] != (log, expected["findings"]):
            raise ValueError("application log differs")
        if any(outputs[key] != expected for key in ("visibility", "verify")):
            raise ValueError("timed visibility report differs")
        actual = outputs["messages"]
        if any(
            actual["findings"][k]["result"] != ("always" if v == "yes" else "never")
            for k, v in single["findings"].items()
        ):
            raise ValueError("individual replay differs")
    return dict(elapsed)


def measure():
    plans = []
    for case in cases():
        ref = Reference(case)
        for start, orders in ref.windows:
            if start:
                plans.extend(_plan(ref, start, path) for path in orders)
    _sweep(plans, 0)
    samples = [_sweep(plans, i + 1) for i in range(len(METHODS))]
    return dict(
        orders=len(plans),
        commits=sum(len(expected["steps"]) for _, expected, _, _ in plans),
        repeats=len(samples),
        samples_ns=samples,
        median_ns={m: int(median(s[m] for s in samples)) for m in METHODS},
    )


if __name__ == "__main__":
    print(canonical(measure()))
