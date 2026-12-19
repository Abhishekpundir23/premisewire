"""Optional local timings on successful lookups, with correctness checks outside the clock."""

from collections import Counter
from statistics import median
from time import perf_counter_ns

from premisewire import canonical, receipt, trace_changes

from .oracle import _classify, findings, windows
from .scenarios import cases

METHODS = ("endpoints", "replay", "ordered", "exhaustive", "all")
REPEATS = 3


def _methods(case, start, paths):
    _, policy, events, goal, _ = case
    before, after = (policy, start), (policy, events)
    orders = [[e.id for e in path] for path in paths]

    def endpoints():
        return [
            _classify([receipt(policy, start, goal), receipt(policy, events, goal)]) for _ in orders
        ]

    def replay():
        result = []
        for path in paths:
            chain = start + path
            records = [receipt(policy, chain[:n], goal) for n in range(len(start), len(chain) + 1)]
            result.append(_classify(records))
        return result

    def exhaustive():
        return findings(
            [dict(order=order, actual=flags) for order, flags in zip(orders, replay(), strict=True)]
        )

    return orders, dict(
        endpoints=endpoints,
        replay=replay,
        ordered=lambda: [trace_changes(before, after, goal, order=order) for order in orders],
        exhaustive=exhaustive,
        all=lambda: trace_changes(before, after, goal),
    )


def _sample(plans, rotation):
    elapsed = Counter()
    for index, (orders, methods) in enumerate(plans):
        answers = {}
        first = (index + rotation) % len(METHODS)
        for name in METHODS[first:] + METHODS[:first]:
            query = methods[name]
            start = perf_counter_ns()
            answer = query()
            elapsed[name] += perf_counter_ns() - start
            answers[name] = answer
            del answer  # No retained last answer to free inside the next timed call.

        if answers["exhaustive"] != answers["all"]["findings"]:
            raise ValueError("timed counts or witnesses differ")
        for order, flags, report in zip(orders, answers["replay"], answers["ordered"], strict=True):
            if report["findings"] != findings([dict(actual=flags, order=order)]):
                raise ValueError("timed ordered replay differs")
        for flags, report in zip(answers["endpoints"], answers["ordered"], strict=True):
            if flags["changed"] != (report["before"] != report["after"]):
                raise ValueError("timed endpoint comparison differs")
    return dict(elapsed)


def study():
    groups = {"empty": [], "saved": []}
    for case in cases():
        for start, paths in windows(case[2]):
            groups["saved" if start else "empty"].append((case, start, paths))
    results = {"repeats": REPEATS}
    for group, fixtures in groups.items():
        plans = [_methods(*entry) for entry in fixtures]
        _sample(plans, 0)
        samples = [_sample(plans, i + 1) for i in range(REPEATS)]
        results[group] = dict(
            windows=len(plans),
            orders=sum(len(paths) for _, _, paths in fixtures),
            updates=sum(len(path) for _, _, paths in fixtures for path in paths),
            samples_ns=samples,
            median_ns={m: median(r[m] for r in samples) for m in METHODS},
        )
    return results


if __name__ == "__main__":
    print(canonical(study()))
