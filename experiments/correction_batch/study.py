"""Score intake and review separately, preserving the original deadlines and caller order."""

import os
import platform
import sqlite3
from hashlib import sha256
from pathlib import Path
from statistics import median

import premisewire as pw

from ..correction_outbox import study as previous
from ..correction_outbox.runner import PROFILES
from ..journal.schedules import require
from .runner import CAPACITY, METHODS, isolated, trial


def fingerprint():
    files = [Path(__file__).with_name(name) for name in ("PLAN.md", "runner.py", "study.py")]
    files.append(Path(pw.__file__).with_name("correction_batch.py"))
    hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
    hashes["prior"] = previous.fingerprint()
    return sha256(pw.canonical(hashes).encode()).hexdigest()


def design():
    for i in range(8):
        for j in range(3):
            for k in (0, 1, 3, 2):
                yield PROFILES[(j + i) % 3], METHODS[(k + i) % 4], i + 1


def _check_passes(row):
    calls = row["calls"]
    batched = row["method"].startswith("batch-")
    limit = 4 if row["method"].endswith("-four") else CAPACITY
    index = 0
    for now, size in row["passes"]:
        require(type(now) is type(size) is int and 0 < size <= limit, "invalid pass")
        require(not index or now >= calls[index - 1][2], "overlapping passes")
        room = CAPACITY - sum(c[6] > now for c in calls[:index])
        due = sum(c[1] <= now for c in calls[index:])
        require(size == min(room, due, limit), "unexpected pass size")
        portion = calls[index : index + size]
        stamps = [c[2] for c in portion]
        require(min(c[7][0] for c in portion) >= stamps[-1], "offered before pass saved")
        require(now <= stamps[0] and stamps == sorted(stamps), "invalid save order")
        require(not batched or stamps[0] == stamps[-1], "partial batch")
        index += size
    require(index == len(calls), "unsaved inputs")
    require(row["commits"] == (len(row["passes"]) if batched else index), "wrong commits")


def metrics(row):
    profile, method, number = row["profile"], row["method"], row["round"]
    require(
        profile in PROFILES and method in METHODS and type(number) is int and number in range(1, 9),
        "unknown trial",
    )
    require(
        all(type(row[k]) is int for k in ("confirmed", "busy", "recovered", "commits")),
        "invalid count",
    )
    for call in row["calls"]:
        require(len(call) == 8 and type(call[-1]) is list and len(call[-1]) == 1, "invalid call")
        require(all(type(t) is int for t in (*call[:-1], *call[-1])), "invalid timing")
    # The original schedule repeats after four rounds. The second set shuffles
    # the cases again without changing the caller or time at any position.
    result = previous.metrics(dict(row, method="fair", round=(number - 1) % 4 + 1))
    require(not result["extra"] and row["busy"] == 0, "unexpected retries")
    _check_passes(row)
    saved, waves = [], {}
    for _, due, save, admit, *_ in row["calls"]:
        saved.append(save - due)
        waves[due] = min(waves.get(due, admit), admit)
    for key in ("cpu_ns", "storage_bytes", "write_bytes", "rss_bytes"):
        value = row[key]
        if key in ("write_bytes", "rss_bytes") and value is None:
            continue
        require(type(value) is int and value >= 0, "invalid cost")
    return dict(
        **result,
        saved_on_time=sum(t <= previous.DEADLINE for t in saved),
        p99_save_ns=sorted(saved)[(99 * len(saved) - 1) // 100],
        first_ns=median(admit - due for due, admit in waves.items()),
        commits=row["commits"],
        write_bytes=row["write_bytes"],
        storage_bytes=row["storage_bytes"],
    )


def summarize(runs):
    require(
        [(r["profile"], r["method"], r["round"]) for r in runs] == list(design()),
        "unexpected trial order",
    )
    totals = ("saved_on_time", "on_time", "late", "followup", "followup_on_time", "commits", "full")
    results = {}
    for profile in PROFILES:
        results[profile] = {}
        scores = {
            m: [metrics(r) for r in runs if r["profile"] == profile and r["method"] == m]
            for m in METHODS
        }
        for method, rows in scores.items():
            results[profile][method] = dict(
                medians={
                    k: median(r[k] for r in rows)
                    for k in rows[0]
                    if k != "by_caller" and all(r[k] is not None for r in rows)
                },
                totals={k: sum(r[k] for r in rows) for k in totals},
                by_caller=[sum(r["by_caller"][i] for r in rows) for i in range(4)],
                new_p99_save_ns=median(r["p99_save_ns"] for r in rows[4:]),
                worst_ns=max(r["max_ns"] for r in rows),
                sender_peak=max(r["sender_peak"] for r in rows),
                receiver_peak=max(r["receiver_peak"] for r in rows),
            )
            if method.startswith("batch-"):
                serial = scores[method.replace("batch-", "serial-")]
                results[profile][method]["lower_p99"] = {
                    k: sum(b[k] < a[k] for a, b in zip(serial, rows, strict=True))
                    for k in ("p99_save_ns", "p99_ns")
                }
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
    require(stamp == fingerprint(), "changed study inputs")
    return dict(study=stamp, **data)
