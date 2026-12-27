"""Count deadlines over every scheduled offer, including explicit busy responses."""

import os
import platform
import sqlite3
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from statistics import median

import premisewire as pw

from ..correction_contention import study as previous
from ..journal.schedules import require
from .runner import isolated, trial
from .trace import METHODS, PROFILES

ROOT = Path(__file__).parent
DEADLINE = 20_000_000


def fingerprint():
    files = [ROOT / name for name in ("PLAN.md", "runner.py", "study.py", "trace.py")]
    files.append(Path(pw.__file__).parent / "correction_receiver.py")
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files}
    hashes["prior"] = previous.fingerprint()
    return sha256(pw.canonical(hashes).encode()).hexdigest()


def design():
    for number, order in enumerate(permutations(METHODS), 1):
        for profile in PROFILES if number % 2 else reversed(PROFILES):
            for method in order:
                yield profile, method, number


def metrics(row):
    require(row["method"] in METHODS and row["profile"] in PROFILES, "unknown comparison")
    require(len(row["calls"]) == 216 and row["recovered"] == 216, "incomplete trace")
    total = [0] * 4
    timely = [0] * 4
    times, waits, events = [], [], []
    for index, (caller, due, admitted, start, finish) in enumerate(row["calls"]):
        group, slot = divmod(index, 36)
        rotation = 6 * (row["round"] - 1)
        expected = ((index % 4 + index // 4 + rotation) % 4, index // 4 * 10_000_000)
        if row["profile"] == "burst":
            expected = ((slot // 9 + group + rotation) % 4, group * 90_000_000)
        require((caller, due) == expected, "changed arrival")
        total[caller] += 1
        if admitted is None:
            require(
                start is None and finish is None and row["method"] == "receiver", "invalid busy"
            )
            continue
        require(due <= admitted <= start <= finish, "invalid timing")
        events.extend([(admitted, caller, 1), (finish, caller, -1)])
        waits.append(start - due)
        times.append(finish - due)
        timely[caller] += finish - due <= DEADLINE
    require(
        total == [54] * 4
        and len(times) == row["confirmed"] > 0
        and row["busy"] == 216 - len(times),
        "inconsistent outcomes",
    )
    depth = 0
    counts = [0] * 4
    for _, caller, change in sorted(events, key=lambda e: (e[0], e[2])):
        counts[caller] += change
        depth = max(depth, sum(counts))
        if row["method"] == "receiver":
            require(counts[caller] <= 4 and depth <= 16, "capacity exceeded")

    def rank(values, p):
        return sorted(values)[(p * len(values) - 1) // 100]

    return dict(
        on_time=sum(timely),
        by_caller=timely,
        least_on_time=min(timely),
        caller_gap=max(timely) - min(timely),
        late=len(times) - sum(timely),
        busy=row["busy"],
        peak=depth,
        p99_wait_ns=rank(waits, 99),
        p99_ns=rank(times, 99),
        max_ns=max(times),
        cpu_ns=row["cpu_ns"],
        rss_bytes=row["rss_bytes"],
    )


def summarize(runs):
    require(
        [(r["profile"], r["method"], r["round"]) for r in runs] == list(design()),
        "incomplete trials",
    )
    result = {}
    for profile in PROFILES:
        result[profile] = {}
        for method in METHODS:
            rows = [metrics(r) for r in runs if r["profile"] == profile and r["method"] == method]
            result[profile][method] = dict(
                medians={
                    key: median(r[key] for r in rows)
                    for key in rows[0]
                    if key != "by_caller" and rows[0][key] is not None
                },
                worst_ns=max(r["max_ns"] for r in rows),
                highest_depth=max(r["peak"] for r in rows),
                totals={key: sum(r[key] for r in rows) for key in ("on_time", "late", "busy")},
                by_caller=[sum(r["by_caller"][i] for r in rows) for i in range(4)],
            )
    return result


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
            require(
                row["confirmed"] == row["recovered"] == 12 and not row["busy"], "unexpected refusal"
            )
            data["checks"].append(
                {k: row[k] for k in ("profile", "method", "confirmed", "busy", "recovered")}
            )
    require(fingerprint() == stamp, "changed inputs")
    return dict(study=stamp, **data)
