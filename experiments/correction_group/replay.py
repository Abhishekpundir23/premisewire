"""Charge both methods for a complete checked response, then examine refusals."""

from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import premisewire as pw
from examples.correction_answer_demo import encode

from ..journal.schedules import reject, require
from .fixture import Host, history


def _run(host, method, phase, pin):
    loads = 0
    before = len(host.frames)
    original = pw.JournalStore._read

    def counted(store, db):
        nonlocal loads
        loads += 1
        return original(store, db)

    with patch.object(pw.JournalStore, "_read", counted):
        start = perf_counter_ns()
        with ExitStack() as stack:
            if phase == "restart":
                host.open(stack, pin)
            result = getattr(host, method)()
        elapsed = perf_counter_ns() - start
    fetched = len(host.frames) - before
    require(fetched == int(phase == "recover"), "incorrect update count")
    require(loads == (1 if method == "group" else len(host.edits)) + fetched, "unexpected loads")
    return result, dict(ns=elapsed, loads=loads, fetches=fetched)


def _fresh(host, final):
    rows = []
    for i, approved in enumerate(host.edits):
        row = pw.correction_answer(**approved, current=final, latest=host.single(i))
        conflict = i == len(host.edits) - 1
        require(
            row["support"] == 1
            and row["opposition"] == int(conflict)
            and row["status"] == ("conflict" if conflict else "supported"),
            "wrong report counts",
        )
        rows.append(row)
    return dict(
        format="premisewire/correction-group/1", receiver="desk", pin=final.pin, answers=rows
    )


def _probes(root, host, opening, final):
    prior = pw.JournalStore(root / "delayed.db", host.source.policy, "desk")
    prior.apply(opening.update(), target=opening.pin)

    def unavailable(saved, target):
        raise OSError("Delivery unavailable")

    def revoked(saved, target):
        host.change(None)
        return host.fetch(saved, target)

    for delivery in (unavailable, revoked):
        reject(pw.refresh_correction_group, host.readers, prior, latest=host.latest, fetch=delivery)
        require(prior.read().pin == opening.pin, "unapproved save")
    reject(host.group)
    # Count rows independently available to the same user at this instant.
    reject(host.readers[0].answer, final, latest=host.single(0))
    hidden = 0
    for i in range(1, len(host.readers)):
        host.readers[i].answer(final, latest=host.single(i))
        hidden += 1
    host.change(2)
    samples = 0

    def renewal():
        nonlocal samples
        samples += 1
        if samples == 2:
            host.change(3)
        return host.latest()

    reject(pw.correction_group, host.readers, final, latest=renewal)
    require(samples == 2 and host.group()["answers"][0]["generation"] == 3, "renewal failed")
    return dict(refused=4, hidden=hidden)


def _vector(host, final, result):
    def approval(a):
        before, after = a["before"], a["after"]
        return dict(
            initial=before.update().hex(),
            opening=before.pin,
            delta=after.update(before.pin).hex(),
            closing=after.pin,
            packet=a["data"].decode(),
            edit=asdict(a["edit"]),
            reviewId=a["review_id"],
            generation=a["generation"],
        )

    return dict(
        policy=asdict(host.source.policy),
        history=final.update().hex(),
        pin=final.pin,
        approvals=[approval(a) for a in host.edits],
        grant=host.latest(),
        packet=pw.canonical(result),
    )


def _advance(host, final):
    samples = 0

    def latest():
        nonlocal samples
        samples += 1
        if samples == 2:
            host.source.record("audit", "assert", "export0.pass", "One further report.")
        return host.latest()

    reject(pw.correction_group, host.readers, final, latest=latest)
    require(samples == 2 and host.observer.pin() != final.pin, "publication did not advance")


def trial(count, size, mode, group_first, *, peer=False):
    order = ("group", "individual") if group_first else ("individual", "group")
    with TemporaryDirectory() as folder, ExitStack() as stack:
        root = Path(folder)
        source, edits, opening = history(root, count, size, mode)
        hosts = {name: Host(root, name, stack, source, edits, opening) for name in order}
        active = stack.enter_context(ExitStack())
        for host in hosts.values():
            host.open(active, opening.pin)
        source.record("audit", "assert", f"!export{count - 1}.pass", "Audit found an error.")
        final = source.journal("desk")
        costs = {}
        expected = None
        for phase in ("recover", "repeat", "restart"):
            if phase == "restart":
                active.close()
            costs[phase] = {}
            for name, host in hosts.items():
                result, costs[phase][name] = _run(host, name, phase, final.pin)
                if expected is None:
                    expected = encode(result)
                require(encode(result) == expected, "group disagreement")
                require(host.frames == [final.update(opening.pin)], "wrong suffix")
        host = hosts["group"]
        host.open(stack, final.pin)
        require(encode(_fresh(host, final)) == expected, "fresh verification mismatch")
        require(
            pw.verify_correction_group(expected, host.readers, final, latest=host.latest) == result,
            "bad group receipt",
        )
        vector = _vector(host, final, result) if peer else None
        probes = _probes(root, host, opening, final)
        if peer and size == 128:
            _advance(host, final)
        return dict(costs=costs, packet=len(expected), frame=len(host.frames[0]), **probes), vector
