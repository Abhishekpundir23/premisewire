"""Measure receiving each suffix and reconstructing the requested decision history."""

from collections import Counter
from functools import partial
from statistics import median
from time import perf_counter_ns

from premisewire import Journal, canonical, cursor, load_packet, pack

from ..changes.scenarios import cases
from ..visibility.reference import Reference, application, boundaries
from .schedules import RECEIVER, require, schedules

METHODS = ("application", "full", "delta", "cached", "with_refresh")


def _refresh(policy, events, packet, start, wire, target):
    cache = load_packet(policy, events, packet)
    return start.apply(wire, target=target, cache=cache)


def _plans(ref):
    events = tuple(ref.events.values())
    empty = Journal(ref.policy, RECEIVER)
    for groups, source, _, _ in schedules(ref):
        opening = ()
        for cut, group in enumerate(groups[:-1], 1):
            opening += group
            start = Journal(ref.policy, RECEIVER, opening, boundaries=boundaries(groups[:cut]))
            suffix = groups[cut:]
            report, log = ref.report(opening, boundaries(suffix))
            cached = source.update(start.pin, cached=True)
            packet = pack(ref.policy, events, cursor(ref.policy, opening))
            methods = dict(
                application=partial(application, ref.policy, ref.goal, opening, suffix),
                full=partial(empty.apply, source.update(), target=source.pin),
                delta=partial(start.apply, source.update(start.pin), target=source.pin),
                cached=partial(start.apply, cached, target=source.pin, cache=events),
                with_refresh=partial(
                    _refresh, ref.policy, opening, packet, start, cached, source.pin
                ),
            )
            yield methods, start.pin, report, log


def _sweep(plans, rotation):
    # Hold the outputs until the timer stops so cleanup and assertions are excluded.
    receive = Counter()
    total = Counter()
    for i, (methods, pin, expected, log) in enumerate(plans):
        offset = (i + rotation) % len(METHODS)
        goal = expected["goal"]
        for name in METHODS[offset:] + METHODS[:offset]:
            call = methods[name]
            start = perf_counter_ns()
            result = call()
            saved = perf_counter_ns()
            if name == "application":
                total[name] += saved - start
                require(result == (log, expected["findings"]), "application log differs")
            else:
                report = result.visibility(goal, since=pin)
                stop = perf_counter_ns()
                receive[name] += saved - start
                total[name] += stop - start
                require(report == expected, "timed history differs")
                del report
            del result
    return dict(receive_ns=receive, total_ns=total)


def measure():
    plans = [plan for case in cases() for plan in _plans(Reference(case))]
    _sweep(plans, 0)
    samples = [_sweep(plans, i + 1) for i in range(len(METHODS))]
    medians = {
        key: {method: median(s[key][method] for s in samples) for method in methods}
        for key, methods in samples[0].items()
    }
    return dict(suffixes=len(plans), repeats=len(samples), samples=samples, medians=medians)


if __name__ == "__main__":
    print(canonical(measure()))
