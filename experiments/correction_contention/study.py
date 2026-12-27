"""Keep the hardware-dependent timing samples separate from the regression comparison."""

import platform
import sqlite3
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from statistics import median

import premisewire as pw

from ..correction_frames import study as frames
from ..journal.schedules import require
from .runner import trial
from .workload import METHODS, WORKERS, WORKLOADS

ROOT = Path(__file__).parent


def fingerprint():
    files = [ROOT / name for name in ("PLAN.md", "workload.py", "runner.py", "study.py")]
    files.append(Path(pw.__file__).parent / "correction_retry.py")
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    hashes["frames"] = frames.fingerprint()
    return sha256(pw.canonical(hashes).encode()).hexdigest()


def design():
    for number, order in enumerate(permutations(METHODS), 1):
        start = (number - 1) % len(WORKLOADS)
        for workload in WORKLOADS[start:] + WORKLOADS[:start]:
            for method in order:
                yield workload, method, number


def metrics(run):
    workers = run["samples_ns"]
    require(len(workers) == WORKERS and all(len(w) == 288 for w in workers), "incomplete samples")
    times = sorted(t for w in workers for t in w)
    elapsed = run["elapsed_ns"]
    require(0 < times[0] and max(map(sum, workers)) <= elapsed, "invalid timing")
    return dict(
        p50_ns=times[(len(times) * 50 - 1) // 100],
        p95_ns=times[(len(times) * 95 - 1) // 100],
        p99_ns=times[(len(times) * 99 - 1) // 100],
        max_ns=times[-1],
        over_10ms=sum(t > 10_000_000 for t in times),
        over_100ms=sum(t > 100_000_000 for t in times),
        calls_per_second=len(times) * 1_000_000_000 / elapsed,
        cpu_ns_per_call=run["cpu_ns"] / len(times),
        bytes=run["bytes"],
    )


def summarize(runs):
    observed = [(r["workload"], r["method"], r["round"]) for r in runs]
    require(observed == list(design()), "incomplete or reordered trials")
    summary = {}
    for workload in WORKLOADS:
        summary[workload] = {}
        for method in METHODS:
            group = [
                metrics(r) for r in runs if r["workload"] == workload and r["method"] == method
            ]
            summary[workload][method] = dict(
                medians={key: median(row[key] for row in group) for key in group[0]},
                worst_ns=max(row["max_ns"] for row in group),
                over_10ms=sum(row["over_10ms"] for row in group),
                over_100ms=sum(row["over_100ms"] for row in group),
            )
    return summary


def study(*, measure=False):
    stamp = fingerprint()
    flows = list(frames.flows())
    require(len(flows) == 216, "changed comparison cases")
    report = dict(study=stamp, checks={})
    runs = []
    for workload, method, number in design():
        if not measure and number > 1:
            break
        run = trial(workload, method, number, flows if measure else flows[:9])
        results = {key: run[key] for key in ("entries", "outcomes", "reopened", "stale")}
        require(report["checks"].setdefault(workload, results) == results, "changed decisions")
        if measure:
            runs.append(run)
    if measure:
        report.update(
            python=platform.python_version(),
            sqlite=sqlite3.sqlite_version,
            runs=runs,
            summary=summarize(runs),
        )
    require(stamp == fingerprint(), "comparison inputs changed")
    return report
