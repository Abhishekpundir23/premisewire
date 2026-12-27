"""Measure confirmation from intended arrival, including persistence and retry delays."""

import os
import platform
import sqlite3
from hashlib import sha256
from pathlib import Path
from statistics import median

import premisewire as pw

from ..correction_backlog import study as previous
from ..journal.schedules import require
from .runner import METHODS, PROFILES, isolated, trial

DEADLINE = 20_000_000


def fingerprint():
    files = [Path(__file__).with_name(name) for name in ("PLAN.md", "runner.py", "study.py")]
    files.append(Path(pw.__file__).with_name("correction_outbox.py"))
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    hashes["prior"] = previous.fingerprint()
    return sha256(pw.canonical(hashes).encode()).hexdigest()


def design():
    for i in range(4):
        for j in range(3):
            for k in (0, 1, 3, 2):
                yield PROFILES[(j + i) % 3], METHODS[(k + i) % 4], i + 1


def _expected(profile, number, index):
    rotation = 6 * (number - 1)
    if profile == "paced":
        return (index % 4 + index // 4 + rotation) % 4, index // 4 * 10_000_000
    group, slot = divmod(index, 36)
    offset, late = slot // 9, 0
    if profile == "followup":
        offset = slot // 7 if slot < 28 else (slot - 28) // 2
        late = int(slot >= 28)
    return (offset + group + rotation) % 4, group * 90_000_000 + late * 5_000_000


def _peak(events, per_caller, limit):
    counts, depth = [0] * 4, 0
    for _, change, caller in sorted(events):
        counts[caller] += change
        depth = max(depth, sum(counts))
        require(0 <= counts[caller] <= per_caller and depth <= limit, "invalid depth")
    require(not any(counts), "did not drain")
    return depth


def metrics(row):
    method, profile, number = row["method"], row["profile"], row["round"]
    require(method in METHODS and profile in PROFILES and number in range(1, 5), "unknown trial")
    require(len(row["calls"]) == row["confirmed"] == row["recovered"] == 216, "lost action")
    direct = method == "direct"
    require(
        type(row["full"]) is int and row["full"] >= 0 and not (direct and row["full"]),
        "invalid deferral count",
    )
    timely = [0] * 4
    last = [-1] * 4
    times, sender, receiver = [], [], []
    extra = retried = retry_on_time = followup = followup_on_time = 0
    for i, (caller, due, saved, admit, start, finish, seen, attempts) in enumerate(row["calls"]):
        require((caller, due) == _expected(profile, number, i), "changed arrival")
        require(
            attempts and due <= attempts[0] <= attempts[-1] <= admit <= start < finish <= seen,
            "invalid timing",
        )
        require(attempts[0] >= last[caller], "out of order")
        last[caller] = admit
        if direct:
            require(saved is None and attempts == [admit] and seen == finish, "invalid direct")
        else:
            require(saved is not None and due <= saved <= attempts[0], "invalid enqueue")
            sender.extend([(saved, 1, caller), (seen, -1, caller)])
            for j, (a, b) in enumerate(zip(attempts[:-1], attempts[1:], strict=True)):
                minimum = 0 if method == "immediate" else 1_000_000 << min(4, j)
                require(b - a >= minimum, "invalid retry interval")
        receiver.extend([(admit, 1, caller), (finish, -1, caller)])
        times.append(seen - due)
        on_time = seen - due <= DEADLINE
        timely[caller] += on_time
        extra += len(attempts) - 1
        if len(attempts) > 1:
            retried += 1
            retry_on_time += on_time
        if profile == "followup" and i % 36 >= 28:
            followup += 1
            followup_on_time += on_time

    per_caller = 54 if direct else (1 if method == "fair" else 4)
    return dict(
        on_time=sum(timely),
        late=216 - sum(timely),
        by_caller=timely,
        least_on_time=min(timely),
        caller_gap=max(timely) - min(timely),
        first=216 - retried,
        first_on_time=sum(timely) - retry_on_time,
        retried=retried,
        retry_on_time=retry_on_time,
        extra=extra,
        full=row["full"],
        followup=followup,
        followup_on_time=followup_on_time,
        sender_peak=_peak(sender, 64, 64),
        receiver_peak=_peak(receiver, per_caller, 216 if direct else 16),
        p99_ns=sorted(times)[(99 * len(times) - 1) // 100],
        max_ns=max(times),
        cpu_ns=row["cpu_ns"],
        rss_bytes=row["rss_bytes"],
    )


def summarize(runs):
    require(
        [(r["profile"], r["method"], r["round"]) for r in runs] == list(design()),
        "unexpected trial order",
    )
    total_keys = (
        "on_time",
        "late",
        "first",
        "first_on_time",
        "retried",
        "retry_on_time",
        "extra",
        "full",
        "followup",
        "followup_on_time",
    )
    results = {}
    for profile in PROFILES:
        results[profile] = {}
        for method in METHODS:
            rows = [metrics(r) for r in runs if r["profile"] == profile and r["method"] == method]
            results[profile][method] = dict(
                medians={
                    k: median(r[k] for r in rows)
                    for k in rows[0]
                    if k != "by_caller" and rows[0][k] is not None
                },
                totals={k: sum(r[k] for r in rows) for k in total_keys},
                by_caller=[sum(r["by_caller"][i] for r in rows) for i in range(4)],
                worst_ns=max(r["max_ns"] for r in rows),
                sender_peak=max(r["sender_peak"] for r in rows),
                receiver_peak=max(r["receiver_peak"] for r in rows),
            )
    return results


def study(*, measure=False):
    stamp = fingerprint()
    if measure:
        affinity = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
        runs = [isolated(*args) for args in design()]
        data = dict(
            runs=runs,
            summary=summarize(runs),
            python=platform.python_version(),
            sqlite=sqlite3.sqlite_version,
            affinity=affinity,
        )
    else:
        data = {"checks": []}
        for profile, method, number in design():
            if number > 1:
                break
            row = trial(profile, method, number, short=True)
            data["checks"].append(
                {k: row[k] for k in ("profile", "method", "confirmed", "recovered")}
            )
    require(fingerprint() == stamp, "changed inputs")
    return dict(study=stamp, **data)
