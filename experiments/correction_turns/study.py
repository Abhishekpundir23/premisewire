"""Reconstruct each turn from the arrival and attempt clocks before scoring."""

import os
import platform
import sqlite3
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from statistics import median

import premisewire as pw

from ..correction_batch import study as previous
from ..correction_outbox.study import DEADLINE
from ..journal.schedules import require
from .runner import CAPACITY, METHODS, PROFILES, isolated, trial


def fingerprint():
    files = [Path(__file__).with_name(name) for name in ("PLAN.md", "runner.py", "study.py")]
    files.append(Path(pw.__file__).with_name("correction_turns.py"))
    hashes = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
    hashes["prior"] = previous.fingerprint()
    return sha256(pw.canonical(hashes).encode()).hexdigest()


def design():
    for i in range(4):
        for j in range(4):
            for k in (0, 1, 3, 2):
                yield PROFILES[(j + i) % 4], METHODS[(k + i) % 4], 15 + i


def _passes(row):
    index = peak = 0
    calls = row["calls"]
    for now, size in row["passes"]:
        require(type(now) is type(size) is int and 0 < size <= CAPACITY, "invalid save")
        require(not index or now >= calls[index - 1][2], "overlapping passes")
        pending = sum(c[5] > now for c in calls[:index])
        due = sum(c[1] <= now for c in calls[index:])
        require(size == min(CAPACITY - pending, due), "wrong intake")
        peak = max(peak, pending + size)
        portion = calls[index : index + size]
        require(all(c[2] == portion[0][2] >= now for c in portion), "partial save")
        index += size
    require(index == len(calls), "missing save")
    return peak


def _schedule(row, short):
    profile, number = row["profile"], row["round"]
    calls, restart = row["calls"], row["restart"]
    size, wave, width = (12, 12, 2) if short else (216, 36, 7)
    require(len(calls) == row["confirmed"] == row["recovered"] == size, "missing confirmation")
    require(len(restart) == (2 if profile == "restart" else 0), "wrong restart count")
    if restart:
        require(all(type(t) is int for t in restart) and 0 < restart[0] < restart[1], "bad pause")
    late, groups = set(), {}
    for i, call in enumerate(calls):
        require(len(call) == 9, "invalid call")
        caller, due, save, admit, finish, seen, seq, tries, starts = call
        require(type(tries) is type(starts) is list, "missing attempts")
        require(all(type(t) is int for t in (*call[:7], *tries, *starts)), "not an integer")
        block, slot = divmod(i, wave)
        follow = slot >= 4 * width
        offset = (slot - 4 * width) // (wave // 4 - width) if follow else slot // width
        spacing = 30 if profile in ("stream", "restart") else 90
        require(caller == (offset + block + 6 * (number - 1)) % 4, "wrong caller")
        require(due == (block * spacing + 5 * follow) * 1_000_000, "wrong arrival")
        if follow:
            late.add(i)
        if profile == "linked" and (follow or slot % width == width // 2):
            groups[i] = (block, caller)
        require(len(tries) == len(starts) and len(tries) in (1, 2), "bad attempt count")
        require(due <= save <= tries[0] <= starts[0], "premature attempt")
        require(tries[-1] <= admit <= starts[-1] <= finish <= seen, "bad delivery clock")
        lost = bool(restart and tries[0] <= restart[0] < seen)
        require(len(tries) == 1 + lost, "wrong retry")
        if lost:
            require(starts[0] <= restart[1] <= tries[1], "retry outside recovery")
        if restart:
            require(all(t <= restart[0] or t >= restart[1] for t in [save, *tries, seen]), "pause")
    if restart:
        count = sum(c[7][0] <= restart[0] for c in calls)
        cutoff = 4 if short else 72
        require(cutoff <= count < cutoff + 4, "wrong interruption point")
        lost = [c[0] for c in calls if len(c[7]) == 2]
        require(lost and len(set(lost)) == len(lost), "wrong lost tickets")
    service = sorted(calls, key=lambda c: c[8][0])
    require([c[6] for c in service] == list(range(1, size + 1)), "wrong decision order")
    return late, groups


def _turns(row, caller, late, groups):
    calls, restart = row["calls"], row["restart"]
    limit = max(0, METHODS.index(row["method"]) - 1)
    indices = [i for i, c in enumerate(calls) if c[0] == caller]
    events = sorted((t, i, j) for i in indices for j, t in enumerate(calls[i][7]))
    for (_, i, j), (next_time, _, _) in pairwise(events):
        if j == len(calls[i][7]) - 1:
            require(calls[i][4] <= next_time, "overlapping caller tickets")
    remaining = indices.copy()
    spent = inversions = 0
    resumed = False
    for at, i, attempt in events:
        if restart and not resumed and at >= restart[1]:
            # Reopen in insertion order, including previously accepted tickets
            # whose confirmations never reached the application.
            remaining = [k for k in indices if calls[k][5] > restart[0]]
            spent = limit if any(calls[k][2] <= restart[0] for k in remaining) else 0
            resumed = True
        ready = [k for k in remaining if calls[k][2] <= at]
        require(ready, "nothing saved")
        head = ready[0]
        first = next((k for k in ready if k in late), head)
        linked = first in groups and any(groups.get(k) == groups[first] for k in ready if k < first)
        expected = first if spent < limit and not linked else head
        require(i == expected, "unexpected turn")
        spent = spent + 1 if i != head else 0
        remaining.remove(i)
        if not attempt:
            inversions += sum(calls[k][6] > calls[i][6] for k in indices if k < i)
    require(not remaining, "lost work")
    return inversions


def metrics(row, *, short=False):
    require(row["profile"] in PROFILES and row["method"] in METHODS, "unknown trial")
    require(type(row["round"]) is int and 15 <= row["round"] <= 18, "bad shuffle")
    for key in (
        "confirmed",
        "recovered",
        "busy",
        "full",
        "cpu_ns",
        "storage_bytes",
        "rss_bytes",
        "write_bytes",
    ):
        value = row[key]
        if key in ("rss_bytes", "write_bytes") and value is None:
            continue
        require(type(value) is int and value >= 0, "bad count")
    require(not row["busy"], "unexpected refusal")
    late, groups = _schedule(row, short)
    calls = row["calls"]
    inversions = sum(_turns(row, c, late, groups) for c in range(4))
    delays = [c[5] - c[1] for c in calls]
    result = dict(
        inversions=inversions,
        peak=_passes(row),
        full=row["full"],
        retries=sum(len(c[7]) - 1 for c in calls),
        restart_ns=row["restart"][1] - row["restart"][0] if row["restart"] else 0,
        worst=[max(c[5] - c[1] for c in calls if c[0] == i) for i in range(4)],
    )
    for name, is_late in (("earlier", False), ("later", True)):
        cohort = [i for i in range(len(calls)) if (i in late) == is_late]
        times = sorted(delays[i] for i in cohort)
        result[name] = sum(t <= DEADLINE for t in times)
        result[name + "_p99_ns"] = times[(99 * len(times) - 1) // 100]
        result[name + "_wait_ns"] = median(calls[i][7][0] - calls[i][2] for i in cohort)
    return dict(
        **result, **{k: row[k] for k in ("cpu_ns", "rss_bytes", "storage_bytes", "write_bytes")}
    )


def summarize(runs):
    require([(r["profile"], r["method"], r["round"]) for r in runs] == list(design()), "coverage")
    results = {}
    for profile in PROFILES:
        results[profile] = {}
        groups = {
            m: [r for r in runs if r["profile"] == profile and r["method"] == m] for m in METHODS
        }
        for method, group in groups.items():
            scores = [metrics(r) for r in group]
            gained = lost = changed = 0
            for base, row in zip(groups["strict"], group, strict=True):
                for a, b in zip(base["calls"], row["calls"], strict=True):
                    was, now = a[5] - a[1] <= DEADLINE, b[5] - b[1] <= DEADLINE
                    gained += now and not was
                    lost += was and not now
                    changed += a[6] != b[6]
            totals = ("earlier", "later", "retries", "inversions", "full")
            results[profile][method] = dict(
                totals={k: sum(s[k] for s in scores) for k in totals},
                medians={
                    k: median(s[k] for s in scores)
                    for k in scores[0]
                    if k not in (*totals, "worst", "peak") and all(s[k] is not None for s in scores)
                },
                peak=max(s["peak"] for s in scores),
                worst=[max(s["worst"][i] for s in scores) for i in range(4)],
                gained=gained,
                lost=lost,
                changed=changed,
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
            if number > 15:
                break
            row = trial(profile, method, number, short=True)
            metrics(row, short=True)
            data["checks"].append(
                {k: row[k] for k in ("profile", "method", "confirmed", "recovered")}
            )
    require(stamp == fingerprint(), "changed study inputs")
    return dict(study=stamp, **data)
