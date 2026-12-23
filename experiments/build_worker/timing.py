"""Interleave the warm direct, cached and separate-process readers. See TIMING.md."""

import platform
import select
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import permutations
from math import ceil
from pathlib import Path
from statistics import median
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter_ns

from premisewire import __version__, answer_build_read, canonical, serve_build_worker
from premisewire.protocol import decode

from ..journal.schedules import require
from .cases import file_hashes, local, prepare, raw

ROUNDS = 36
WARM = 2
GROUPS = {
    "available": ("current", "corrected", "renewed", "gap"),
    "failed": ("swapped", "missing"),
    "skipped": ("withdrawn", "recaptured"),
}
ORDERS = list(permutations(("direct", "cache", "worker")))


def _schedule(trials):
    for i in range(-WARM, ROUNDS):
        for pos in range(len(trials)):
            index = (i + pos) % len(trials)
            yield i, index, ORDERS[(i + index) % len(ORDERS)]


@contextmanager
def _reader(root, inputs, trials):
    # Schedule the worker independently. Neither the socket request nor the
    # reader's control pipe can supply a database filename to the handler.
    schedule = [trials[n] for _, n, _ in _schedule(trials) if trials[n].contacts]
    pending = iter(schedule)
    reads = 0
    explanation = raw(inputs["explanation"])

    def handle(request):
        trial = next(pending)

        def authority():
            nonlocal reads
            reads += 1
            return trial.opening

        return answer_build_read(
            request,
            root / trial.name / "active.sqlite",
            explanation,
            inputs["left"],
            inputs["right"],
            expected=inputs["expected"],
            authority=authority,
        )

    with TemporaryDirectory(dir="/tmp") as tmp, ThreadPoolExecutor(1) as pool:
        channel = Path(tmp) / "bench.sock"
        ready = Event()
        task = pool.submit(
            serve_build_worker, channel, handle, requests=len(schedule), timeout=10, ready=ready.set
        )
        require(ready.wait(5), "worker did not start")
        config = dict(inputs=inputs, states=[t.opening for t in trials], channel=str(channel))
        with Popen(["node", Path(__file__).with_suffix(".mjs")], stdin=PIPE, stdout=PIPE) as peer:
            try:
                peer.stdin.write(raw(config) + b"\n")

                def read(index):
                    peer.stdin.write(raw(index) + b"\n")
                    peer.stdin.flush()
                    require(select.select([peer.stdout], [], [], 10)[0], "reader timeout")
                    result = decode(peer.stdout.readline(8192))
                    return result["elapsed"], result["packet"]

                yield read
                peer.stdin.close()
                require(peer.wait(timeout=10) == 0, "reader failed")
            finally:
                if peer.poll() is None:
                    peer.kill()
        task.result()
        require(next(pending, None) is None and reads == 2 * len(schedule), "worker reads")


def measure():
    samples = []
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        inputs, trials, row = prepare(root)
        trials = trials[:8]
        before = file_hashes(root)
        require(set(t.name for t in trials) == set(sum(GROUPS.values(), ())), "timing cases")
        cached = trials[0].opening["permission"], row
        with _reader(root, inputs, trials) as read:
            for i, index, order in _schedule(trials):
                trial = trials[index]
                expected = trial.packet(inputs)
                times = {}
                for method in order:
                    wanted = expected
                    if method == "worker":
                        elapsed, result = read(index)
                    else:
                        cache = cached if method == "cache" else None
                        counts = Counter()
                        start = perf_counter_ns()
                        result = local(root, inputs, trial, counts, cached=cache)
                        elapsed = perf_counter_ns() - start
                        key = "cache_attempts" if cache else "journal_attempts"
                        require(counts["reader_reads"] == 2 and counts[key] == trial.contacts, key)
                        if cache and trial.status == "replaced":
                            wanted = dict(expected, status="unavailable", current=None)
                        elif cache and trial.name in GROUPS["failed"]:
                            wanted = dict(expected, status="current", current=inputs["previous"])
                    require(raw(result) == raw(wanted), "unexpected " + method + " packet")
                    times[method] = elapsed
                if i >= 0:
                    samples.append(dict(case=trial.name, order=order, ns=times))
        require(file_hashes(root) == before, "fixture changed")
    return samples


def summarize(samples):
    def report(rows):
        result = {"blocks": len(rows)}
        for key in ORDERS[0]:
            times = sorted(r[key] for r in rows)
            result[key] = dict(median=median(times), p95=times[ceil(0.95 * len(times)) - 1])
        result["paired_extra"] = median(r["worker"] - r["direct"] for r in rows)
        return result

    require(len(samples) == ROUNDS * 8, "missing samples")
    for cases in GROUPS.values():
        for name in cases:
            counts = Counter(tuple(s["order"]) for s in samples if s["case"] == name)
            require(counts == {order: ROUNDS // 6 for order in ORDERS}, "unbalanced order")
    return dict(
        all=report([s["ns"] for s in samples]),
        **{
            group: report([s["ns"] for s in samples if s["case"] in names])
            for group, names in GROUPS.items()
        },
    )


if __name__ == "__main__":
    rows = measure()
    print(
        canonical(
            dict(
                version=__version__,
                node=check_output(["node", "--version"], text=True).strip(),
                python=platform.python_version(),
                os=platform.system(),
                arch=platform.machine(),
                sqlite=sqlite3.sqlite_version,
                samples=rows,
                summary_ns=summarize(rows),
            )
        )
    )
