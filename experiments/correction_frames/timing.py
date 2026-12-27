"""Timing diagnostics are deliberately separate from deterministic comparisons."""

import platform
import statistics
from pathlib import Path
from subprocess import run
from time import perf_counter_ns

import premisewire as pw
from premisewire.protocol import decode

from ..journal.schedules import require


def roundtrip(method, envelope, route):
    if method == "pws1":
        frame = pw.pack_correction_submission(envelope, **route)
        return pw.unpack_correction_submission(frame, **route)
    raw = pw.read_correction_submission(envelope, **route)
    if method == "routed":
        return pw.canonical(pw.correction_submission(raw, **route)).encode()
    return envelope


def python(vectors):
    batch = [
        (v["envelope"].encode(), dict(conversation=v["conversation"], stage=v["stage"]))
        for v in vectors
    ]
    times = dict(json=[], pws1=[], routed=[])
    order = list(times)
    for i in range(36):
        for method in order:
            start = perf_counter_ns()
            for envelope, route in batch:
                require(
                    roundtrip(method, envelope, route) == envelope,
                    "different envelope during timing",
                )
            elapsed = perf_counter_ns() - start
            if i >= 6:
                times[method].append(round(elapsed / len(batch)))
        order.append(order.pop(0))
    return dict(version=platform.python_version(), times=times)


def summary(version, times):
    result = dict(version=version)
    for method, samples in times.items():
        require(len(samples) == 30 and min(samples) > 0, "incomplete timing series")
        result[method] = dict(
            median_ns=round(statistics.median(samples)), p95_ns=sorted(samples)[28]
        )
    return result


def measure(vectors):
    local = python(vectors)
    peer = run(
        ["node", Path(__file__).with_name("timing.mjs")],
        input=pw.canonical(vectors).encode(),
        capture_output=True,
        timeout=60,
        check=True,
    )
    return dict(python=summary(**local), node=summary(**decode(peer.stdout)))
