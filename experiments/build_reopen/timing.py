"""Interleave the four scripted readers and separately time real SQLite rechecks."""

import platform
import sqlite3
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import premisewire as pw
from examples.build_reopen_demo import SCENARIOS, create
from premisewire.protocol import decode

from ..journal.schedules import require
from .__main__ import expected, inputs, raw
from .cases import cases
from .policies import Host, local

POLICIES = ("cache", "second", "guarded", "paired")


def _policies(fixtures):
    for case in fixtures:
        args = inputs(case)
        opts = dict(expected=case["host"], bookmark=case["bookmark"])
        for trial in case["trials"]:
            name = trial["name"]
            checked = expected(case["bookmark"], trial)
            # One untimed preparation and check per operation, then rotate
            # the starting method so each occupies every position once.
            for policy in POLICIES:
                if policy != "paired":
                    local(policy, case, Host(trial))
            warm = pw.refresh_build_followup(*args, **opts, **Host(trial).callbacks())
            require(raw(warm) == raw(checked), name)
            for index in range(len(POLICIES)):
                values = {}
                for policy in POLICIES[index:] + POLICIES[:index]:
                    host = Host(trial)
                    if policy == "paired":
                        callbacks = host.callbacks()
                        start = perf_counter_ns()
                        result = pw.refresh_build_followup(*args, **opts, **callbacks)
                    else:
                        start = perf_counter_ns()
                        result = local(policy, case, host)
                    values[policy] = perf_counter_ns() - start
                    if policy == "paired":
                        require(result == checked and host.reads == trial["reads"], name)
                yield dict(
                    review=case["name"], trial=name, status=trial["status"], order=index, ns=values
                )


def _prepare(folder, scenario):
    result = create(folder, scenario)

    def read(name):
        return (folder / (name + ".json")).read_bytes()

    polls = [decode(read("start")), decode(read("final"))]
    args = (
        folder / "journal.sqlite",
        folder / "next-journal.sqlite",
        read("answer"),
        read("plan"),
        read("previous"),
        read("explanation"),
        polls,
        polls,
    )
    options = dict(
        expected=decode(read("context")),
        bookmark=decode(read("bookmark")),
        authority=lambda: decode(read("authority")),
    )

    def check():
        start = perf_counter_ns()
        fresh = pw.refresh_build_followup_journals(*args, **options)
        elapsed = perf_counter_ns() - start
        require(raw(fresh) == raw(result), "SQLite refresh differed from the demo")
        return elapsed

    return check


def _sqlite(root):
    operations = {name: _prepare(root / name, name) for name in SCENARIOS}
    for operation in operations.values():
        operation()
    for index in range(30):
        cut = index % len(SCENARIOS)
        yield {key: operations[key]() for key in SCENARIOS[cut:] + SCENARIOS[:cut]}


def summarize(samples):
    def stats(values):
        seq = sorted(values)
        require(all(type(x) is int and x > 0 for x in seq), "expected positive intervals")
        return dict(n=len(seq), median=median(seq), p95=seq[ceil(0.95 * len(seq)) - 1])

    groups = defaultdict(list)
    for row in samples["policies"]:
        key = "display" if row["status"] in ("current", "replaced") else "withheld"
        groups[key].append(row)
    summary = {}
    for key, rows in groups.items():
        summary[key] = {policy: stats(row["ns"][policy] for row in rows) for policy in POLICIES}
    summary["sqlite"] = {k: stats(row[k] for row in samples["sqlite"]) for k in SCENARIOS}
    return summary


def measure():
    fixtures = list(cases())
    with TemporaryDirectory() as temp:
        samples = dict(policies=list(_policies(fixtures)), sqlite=list(_sqlite(Path(temp))))
    return dict(
        samples=samples,
        summary_ns=summarize(samples),
        python=platform.python_version(),
        system=platform.system(),
        machine=platform.machine(),
        sqlite=sqlite3.sqlite_version,
        version=pw.__version__,
    )


if __name__ == "__main__":
    print(pw.canonical(measure()))
