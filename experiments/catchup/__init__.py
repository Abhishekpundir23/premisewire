"""Reconstruct each offline review window once, with no interim acknowledgments."""

import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

from premisewire import WireError, canonical
from premisewire.ledger import ReviewLedger

from ..ledger import _reference
from ..ledger.application import _update
from ..ledger.scenarios import NOTES, VERSIONS, answers, histories
from ..policy_exchange.scenarios import lookup
from .scenarios import batch

METHODS = ("endpoint", "replay", "sequential", "catchup")


def _plan(history):
    steps = history.steps
    if tuple(s.version for s in steps) != VERSIONS:
        raise ValueError("expected the five policy versions in order")
    final = steps[-1].feed["samples"]
    for epoch, step in enumerate(steps, 1):
        approval = step.host["approval"]
        samples = step.feed["samples"]
        if approval["epoch"] != epoch or samples != final[: len(samples)]:
            raise ValueError("unexpected timeline or divergent history")
        if answers(lookup(step.feed, approval["opening"]), step.version) != step.answers:
            raise ValueError("job lookup differs from raw export labels")
    for end in (4, 5):
        rows = [row for note in NOTES if (row := _reference(steps, 1, end, note))]
        yield history.key, steps[:end], batch(steps[:end]), rows


def _direct(steps):
    """Trusted local jobs and revision catalog. No receipt checks or database writes."""
    feed = steps[-1].feed
    opening = steps[0].host["approval"]["opening"]

    def read(step):
        prefix = dict(feed, samples=feed["samples"][: len(step.feed["samples"])])
        return answers(lookup(prefix, opening), step.version)

    state = dict(answers=read(steps[0]), pending=[])
    for step in steps[1:]:
        _update(state, read(step), step.host["approval"]["epoch"])
    return state["pending"]


def _sequential(ledger, steps):
    """Reference for a receiver that originally processed each approval while it was live."""
    for step in steps[1:]:
        report = ledger.advance(*step.args())
        if report["action"] != "advanced":
            raise ValueError("ordered reference failed to advance")
    return report


def _snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        (row,) = db.execute("SELECT reviewer,case_id,body,checksum FROM review_ledgers")
    return row


def _sizes(messages, state):
    """One logical input per operation. Shared table catalog and SQLite pages excluded."""
    return dict(
        feed=sum(len(canonical(s.feed).encode()) for s in messages),
        authority=sum(len(canonical(s.host).encode()) for s in messages),
        stamp=sum(len(s.stamp) for s in messages),
        retained=sum(len(value.encode()) for value in state),
    )


def _probes(ledger, path, steps, delivery):
    original = _snapshot(path)
    outcomes = {}
    for name, damaged in (
        ("omission", (steps[0], *steps[2:])),
        ("reorder", (steps[0], steps[2], steps[1], *steps[3:])),
    ):
        try:
            ledger.catch_up(*batch(damaged).args())
        except WireError:
            outcomes[name] = "rejected"
        else:
            raise ValueError(f"{name} accepted")
        if _snapshot(path) != original:
            outcomes[name] = "partial"

    host = delivery.host

    def withdraw(pin):
        nonlocal host
        host = {"grant": "none"}
        return delivery.tables[pin]

    _, feed, _, stamps = delivery.args()
    denied = ledger.catch_up(lambda: host, feed, withdraw, stamps)
    if host != {"grant": "none"} or denied != {"action": "deny"}:
        raise ValueError("expected denial on withdrawal during table load")
    outcomes["withdraw"] = denied["action"] if _snapshot(path) == original else "partial"
    return outcomes


def _check(report, expected, step):
    approval = step.host["approval"]
    header = dict(
        action="advanced",
        epoch=approval["epoch"],
        case=approval["case"],
        reviewer=approval["reviewer"],
    )
    if report != dict(header, pending=report["pending"]):
        raise ValueError("wrong final decision")
    rows = [dict(item) for item in report["pending"]]
    for row in rows:
        stamp = row.pop("ticket")
        if len(stamp) != 64 or bytes.fromhex(stamp).hex() != stamp:
            raise ValueError("invalid acknowledgment ticket")
    if rows != expected:
        raise ValueError("summary differs from observed transitions")


def _window(directory, index, plan, rotation, wall, cpu):
    key, steps, delivery, truth = plan
    paths = {m: directory / f"{index}-{m}.db" for m in ("sequential", "catchup")}
    ledgers = {m: ReviewLedger(p) for m, p in paths.items()}
    for ledger in ledgers.values():
        result = ledger.enroll(*steps[0].args())
        if result["action"] != "enrolled" or result["pending"]:
            raise ValueError("expected an empty enrolled baseline")

    receiver = ledgers["catchup"]
    controls = {} if rotation else _probes(receiver, paths["catchup"], steps, delivery)
    if "partial" in controls.values():
        raise ValueError("a rejected or denied window left a partial update")
    calls = dict(
        endpoint=lambda: _direct((steps[0], steps[-1])),
        replay=lambda: _direct(steps),
        sequential=lambda: _sequential(ledgers["sequential"], steps),
        catchup=lambda: receiver.catch_up(*delivery.args()),
    )
    results = {}
    offset = (index + rotation) % len(METHODS)
    for name in METHODS[offset:] + METHODS[:offset]:
        if rotation:
            start, tick = perf_counter_ns(), process_time_ns()
        results[name] = calls[name]()
        if rotation:
            cpu[name] += process_time_ns() - tick
            wall[name] += perf_counter_ns() - start

    if results["replay"] != truth:
        raise ValueError("trusted replay differs from raw export labels")
    report = results["catchup"]
    _check(report, truth, steps[-1])
    state = _snapshot(paths["catchup"])
    sequential = _snapshot(paths["sequential"])
    if results["sequential"] != report or sequential != state:
        raise ValueError("different sequential report, ticket or stored state")
    if not rotation:
        retry = ReviewLedger(paths["catchup"]).catch_up(*delivery.args())
        if retry != dict(report, action="duplicate") or _snapshot(paths["catchup"]) != state:
            raise ValueError("retry changed the report or applied a second update")
        controls["retry"] = retry["action"]

    return dict(
        key=key,
        epoch=len(steps),
        steps=[
            dict(epoch=i, version=s.version, revision=len(s.feed["samples"]), answers=s.answers)
            for i, s in enumerate(steps, 1)
        ],
        expected=[n["id"] for n in truth],
        endpoint=[n["id"] for n in results["endpoint"]],
        replay=[n["id"] for n in results["replay"]],
        sequential=[n["id"] for n in results["sequential"]["pending"]],
        catchup=[n["id"] for n in report["pending"]],
        pending=report["pending"],
        sizes=dict(sequential=_sizes(steps[1:], sequential), catchup=_sizes([delivery], state)),
        controls=controls,
    )


def _sweep(plans, rotation):
    wall, cpu = Counter(), Counter()
    with TemporaryDirectory() as root:
        directory = Path(root).absolute()
        rows = [_window(directory, i, plan, rotation, wall, cpu) for i, plan in enumerate(plans)]
    return rows, dict(cpu_ns=cpu, wall_ns=wall)


def _score(rows, method):
    found = missed = extra = 0
    for row in rows:
        expected = set(row["expected"])
        selected = set(row[method])
        if len(selected) != len(row[method]):
            raise ValueError("duplicate pending note")
        found += len(selected)
        missed += len(expected - selected)
        extra += len(selected - expected)
    return dict(pending=found, missed=missed, unnecessary=extra)


def study(*, details=False, measure=False):
    """Score final queues after two or three missed approvals, followed by one current one."""
    corpus = list(histories())
    if (
        len(corpus) != 72
        or len({h.key for h in corpus}) != 72
        or len({h.steps[-1].feed["digest"] for h in corpus}) != 72
    ):
        raise ValueError("expected 72 distinct synthetic histories")
    plans = [plan for h in corpus for plan in _plan(h)]
    rows, _ = _sweep(plans, 0)
    controls = Counter(event for row in rows for event in row["controls"])
    if controls != dict.fromkeys(("omission", "reorder", "withdraw", "retry"), len(rows)):
        raise ValueError("missing recovery probes")
    sizes = {}
    for name in ("sequential", "catchup"):
        total = Counter()
        for row in rows:
            total.update(row["sizes"][name])
        sizes[name] = dict(total)
    report = dict(
        histories=len(corpus),
        windows=len(rows),
        notes=len(rows) * len(NOTES),
        required=sum(len(r["expected"]) for r in rows),
        methods={method: _score(rows, method) for method in METHODS},
        endpoint_multiple_updates=sum(
            n["updates"] > 1 and n["id"] in row["endpoint"] for row in rows for n in row["pending"]
        ),
        controls=dict(controls),
        partial_updates=sum(
            outcome == "partial" for row in rows for outcome in row["controls"].values()
        ),
        sizes=sizes,
    )
    if details:
        report["rows"] = rows
    if measure:
        reference = [dict(row, controls={}) for row in rows]
        samples = []
        for rotation in range(1, 4):
            timed, times = _sweep(plans, rotation)
            if timed != reference:
                raise ValueError("timing changed recovery outcomes")
            samples.append(times)
        report["timing"] = dict(repeats=len(samples))
        for clock in ("cpu_ns", "wall_ns"):
            report["timing"][clock] = {m: median(t[clock][m] for t in samples) for m in METHODS}
    return report
