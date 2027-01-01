"""Recheck the synthetic cases in Node.js or time the two matching rules separately."""

import argparse
from statistics import median
from time import perf_counter_ns

import premisewire as pw

from .design import fingerprint, schedule, select
from .replay import replay
from .score import rules


def measure(trials, method):
    jobs = [(t.question, t.menu(i)) for t in trials for i in range(len(t.options))]
    times = []
    select(method, *jobs[0])
    for question, choices in jobs:
        start = perf_counter_ns()
        select(method, question, choices)
        times.append(perf_counter_ns() - start)
    return dict(median_ns=median(times), max_ns=max(times), rankings=len(times))


def check(*, timing=False):
    questions, peer = replay(peer=not timing)
    trials = schedule(questions)
    if timing:
        return dict(study=fingerprint(), **{m: measure(trials, m) for m in ("exact", "overlap")})
    return dict(
        study=fingerprint(), peer=peer, **{m: rules(trials, m) for m in ("ask", "exact", "overlap")}
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--time-rules", action="store_true")
    print(pw.canonical(check(timing=parser.parse_args().time_rules)))
