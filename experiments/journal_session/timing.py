"""Matched local SQLite costs for a four-update stream and a lost reply."""

import sqlite3
from contextlib import nullcontext
from itertools import pairwise, permutations
from pathlib import Path
from platform import python_version
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import Journal, JournalStore, canonical, parse

from ..journal.schedules import RECEIVER, require
from . import PLAN, check, study

SIZES = (0, 12, 124, 508, 1020, 2044)
ORDERS = tuple(permutations(("ordinary", "persistent", "short")))
WARMUPS = 2
ROUNDS = len(ORDERS) * 2


def prepare(size, cached):
    lines = ["wire 1 hire", "source bench serviceable"]
    for i in range(1, size + 5):
        change = '+ serviceable "Inspected"' if i % 2 else f'- bench:{i - 1} "Withdrawn"'
        lines.append(f"bench:{i} {change}")
    policy, events = parse("\n".join(lines))
    steps = [dict(kind="commit", events=[e.id]) for e in events]
    keys = [
        Journal(policy, RECEIVER, events[:i], boundaries=steps[:i]) for i in range(size, size + 5)
    ]
    deliveries = [
        (a.pin, b.update(a.pin, cached=cached), b.pin, b.events if cached else None)
        for a, b in pairwise(keys)
    ]
    _, data, target, cache = deliveries[-1]
    # A retry sends exactly the same frame. Only the pin for opening a fresh
    # session has changed, since this application already observed the commit.
    deliveries.append((target, data, target, cache))
    return policy, keys, deliveries


def _trial(path, method, policy, keys, deliveries):
    store = JournalStore(path, policy, RECEIVER)
    base = keys[0]
    store.apply(base.update(), target=base.pin)
    results = []
    calls = []
    persistent = method == "persistent"
    start = perf_counter_ns()
    with store.session(target=base.pin) if persistent else nullcontext(store) as writer:
        entered = perf_counter_ns()
        for prior, data, target, cache in deliveries:
            before = perf_counter_ns()
            if method == "short":
                with store.session(target=prior) as once:
                    out = once.apply(data, target=target, cache=cache)
            else:
                out = writer.apply(data, target=target, cache=cache)
            calls.append(perf_counter_ns() - before)
            results.append(out)
        leaving = perf_counter_ns()
    stopped = perf_counter_ns()
    for saved, expected in zip(results, [*keys[1:], keys[-1]], strict=True):
        check(saved, expected)
    check(JournalStore(path, policy, RECEIVER, read_only=True).read(), keys[-1])
    return dict(
        enter=entered - start if persistent else 0,
        first=calls[0],
        second=calls[1],
        third=calls[2],
        fourth=calls[3],
        writes=sum(calls[:-1]),
        retry=calls[-1],
        close=stopped - leaving if persistent else 0,
        stream=stopped - start,
    )


def sweep(size, cached, *, rounds=ROUNDS, warmups=WARMUPS):
    plan = prepare(size, cached)
    samples = []
    for i in range(-warmups, rounds):
        order = ORDERS[i % len(ORDERS)]
        with TemporaryDirectory() as root:
            values = {name: _trial(Path(root) / f"{name}.db", name, *plan) for name in order}
        if i >= 0:
            samples.append(dict(order=order, ns=values))
    medians = {
        name: {
            field: int(median(row["ns"][name][field] for row in samples))
            for field in samples[0]["ns"][name]
        }
        for name in ORDERS[0]
    }
    wins = {
        method: sum(
            row["ns"][method]["stream"] < row["ns"]["ordinary"]["stream"] for row in samples
        )
        for method in ("persistent", "short")
    }
    return dict(opening=size, cached=cached, median_ns=medians, wins=wins, samples=samples)


def measure():
    study()
    require(ROUNDS == 12 and WARMUPS == 2, "changed measurement plan")
    cases = [sweep(size, cached) for size in SIZES for cached in (False, True)]
    return dict(
        plan=PLAN,
        python=python_version(),
        sqlite=sqlite3.sqlite_version,
        warmups=WARMUPS,
        rounds=ROUNDS,
        cases=cases,
    )


if __name__ == "__main__":
    print(canonical(measure()))
