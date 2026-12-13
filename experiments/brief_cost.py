"""Local cost of four readers over the frozen current decisions.

Measure in-process time only, from in-memory inputs to a Python return
value. Preparation, input loading, transport and output encoding are excluded.
A fixed MCP snapshot and a conventional comparison over prevalidated inputs
have narrower guarantees than a full replay at read time.
"""

from collections import defaultdict
from statistics import median
from time import perf_counter_ns

from premisewire import assess_acceptance, canonical, present_acceptance
from premisewire.mcp import _Brief

from .brief import _application, _choices, _claim, _inputs


def _measure(fixture, snapshot, proposal, start):
    wire, trusted, _, expected = fixture

    def application():
        current = _claim(wire, _application(wire, trusted))
        return current, proposal == canonical(current)

    def direct():
        return _claim(wire, assess_acceptance(wire, **trusted))

    def brief():
        return present_acceptance(wire, proposal=proposal, **trusted)

    def fixed():
        return snapshot.call("get_brief", {"proposal": proposal})

    readers = [application, direct, brief, fixed]
    results, elapsed = {}, {}
    i = start % len(readers)
    for read in readers[i:] + readers[:i]:
        before = perf_counter_ns()
        value = read()
        elapsed[read.__name__] = perf_counter_ns() - before
        results[read.__name__] = value
    current, matches = results["application"]
    result = results["brief"]
    if not (
        current == results["direct"] == result["claim"] == expected
        and results["fixed"] == result
        and result["comparison"]["outcome"] == ("matched" if matches else "mismatch")
    ):
        raise ValueError("timed reader diverged")
    return elapsed


def benchmark():
    """Rotate call order evenly, after one unmeasured pass per history."""
    fixtures, tasks = _inputs()
    snapshots = {}
    for key, fixture in fixtures.items():
        wire, trusted, _, claim = fixture
        snapshots[key] = _Brief(wire, **trusted)
        _measure(fixture, snapshots[key], canonical(claim), 0)
    timings = defaultdict(list)
    for start, (key, _, decision) in enumerate(_choices(tasks)):
        fixture = fixtures[key]
        proposal = canonical(fixture[3] | {"decision": decision})
        for name, ns in _measure(fixture, snapshots[key], proposal, start).items():
            timings[name].append(ns)
    return {
        key: dict(
            samples=len(values),
            median_ns=round(median(values)),
            p95_ns=sorted(values)[(95 * len(values) - 1) // 100],
        )
        for key, values in timings.items()
    }


if __name__ == "__main__":
    print(canonical(benchmark()))
