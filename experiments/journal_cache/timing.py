"""Compare cache reuse, cache creation and inline evidence on matched SQLite streams."""

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from platform import python_version
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from premisewire import Journal, JournalStore, canonical

from ..journal.schedules import RECEIVER, require
from ..journal_session import check
from ..journal_session.timing import SIZES, prepare
from . import MODES, PLAN, study

METHODS = (*MODES, "build")
# Balanced Latin square. Every immediate predecessor occurs once per cycle.
ORDERS = tuple(tuple(METHODS[(n + i) % 4] for i in (0, 1, 3, 2)) for n in range(4))
ROUNDS = 12
WARMUPS = 2


@dataclass(frozen=True)
class Delivery:
    full: bytes
    compact: bytes
    target: str
    events: list
    source: Journal
    feed: bytes


def workload(size):
    policy, keys, inputs = prepare(size, False)
    records = []
    previous = None
    for i, key in enumerate(keys):
        source = Journal(policy, "archive", key.events, boundaries=key.boundaries)
        feed = source.update(previous)
        previous = source.pin
        if i == 0:
            initial = (feed, source.pin)
        else:
            start, full, target, _ = inputs[i - 1]
            records.append(
                Delivery(
                    full, key.update(start, cached=True), target, list(source.events), source, feed
                )
            )
    return policy, keys, initial, records


def costs(initial, records):
    def total(frames):
        return sum(map(len, frames)) + len(frames[-1])

    full = total([d.full for d in records])
    compact = total([d.compact for d in records])
    feed = len(initial[0]) + sum(len(d.feed) for d in records)
    return dict(inline=full, list=compact, checked=compact, build=compact + feed)


def _run(store, method, policy, opening, initial, records):
    source = None
    cache = None
    outputs = []
    received = []
    provision = 0
    t0 = perf_counter_ns()
    if method == "build":
        source = Journal(policy, "archive").apply(initial[0], target=initial[1])
    t1 = perf_counter_ns()
    with store.session(target=opening) as session:
        t2 = perf_counter_ns()
        for d in records:
            if method == "build":
                start = perf_counter_ns()
                source = source.apply(d.feed, target=d.source.pin)
                provision += perf_counter_ns() - start
                cache = source
            elif method == "list":
                cache = d.events
            elif method == "checked":
                cache = d.source
            frame = d.full if method == "inline" else d.compact
            start = perf_counter_ns()
            saved = session.apply(frame, target=d.target, cache=cache)
            received.append(perf_counter_ns() - start)
            outputs.append(saved)
        start = perf_counter_ns()
        retry = session.apply(frame, target=d.target, cache=cache)
        retry_ns = perf_counter_ns() - start
    stop = perf_counter_ns()
    if source is not None:
        check(source, d.source)
    return [*outputs, retry], dict(
        initial=t1 - t0 if method == "build" else 0,
        updates=provision,
        enter=t2 - t1,
        writes=sum(received),
        retry=retry_ns,
        stream=stop - t0,
    )


def _restart(path, method, policy, frame, target):
    start = perf_counter_ns()
    with JournalStore(path, policy, RECEIVER).session(target=target) as session:
        cache = None
        if method == "list":
            cache = list(session.journal.events)
        elif method != "inline":
            cache = session.journal
        restored = session.apply(frame, target=target, cache=cache)
    return restored, perf_counter_ns() - start


def _trial(path, method, policy, keys, initial, records):
    base = keys[0]
    store = JournalStore(path, policy, RECEIVER)
    store.apply(base.update(), target=base.pin)
    results, row = _run(store, method, policy, base.pin, initial, records)
    for actual, key in zip(results, [*keys[1:], keys[-1]], strict=True):
        check(actual, key)
    # After losing the source, only the frame and trusted pin are needed for this retry.
    d = records[-1]
    frame = d.full if method == "inline" else d.compact
    restored, row["restart"] = _restart(path, method, policy, frame, d.target)
    check(restored, keys[-1])
    return row


def sweep(size, *, rounds=ROUNDS, warmups=WARMUPS):
    plan = workload(size)
    samples = []
    for i in range(-warmups, rounds):
        order = ORDERS[i % len(ORDERS)]
        with TemporaryDirectory() as root:
            ns = {name: _trial(Path(root) / f"{name}.db", name, *plan) for name in order}
        if i >= 0:
            samples.append(dict(order=order, ns=ns))
    medians = {
        name: {
            k: int(median(row["ns"][name][k] for row in samples)) for k in samples[0]["ns"][name]
        }
        for name in METHODS
    }
    wins = {
        name: {
            other: sum(row["ns"][name]["stream"] < row["ns"][other]["stream"] for row in samples)
            for other in ("inline", "list")
        }
        for name in ("checked", "build")
    }
    return dict(
        opening=size, frame_bytes=costs(*plan[2:]), median_ns=medians, wins=wins, samples=samples
    )


def measure():
    study()
    require(
        ROUNDS == 12 and WARMUPS == 2 and SIZES == (0, 12, 124, 508, 1020, 2044), "changed plan"
    )
    return dict(
        plan=PLAN,
        python=python_version(),
        sqlite=sqlite3.sqlite_version,
        warmups=WARMUPS,
        rounds=ROUNDS,
        cases=[sweep(size) for size in SIZES],
    )


if __name__ == "__main__":
    print(canonical(measure()))
