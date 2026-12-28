"""Deliver scheduled replies and interrupt one profile with outstanding tickets."""

import json
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns, sleep

import premisewire as pw

from ..correction_backlog.runner import peak_bytes
from ..correction_backlog.trace import CALLERS, audit, prepare
from ..correction_batch.runner import CAPACITY, _save, _writes
from ..correction_contention.workload import entries
from ..correction_outbox.runner import arrivals
from ..journal.schedules import require

PROFILES = ("spaced", "linked", "stream", "restart")
METHODS = ("fair", "strict", "one", "two")


def workload(profile, number, short):
    offers = arrivals("followup", number, short)
    routes = {}
    width = 2 if short else 7
    for i, o in enumerate(offers):
        wave, slot = divmod(i, 12 if short else 36)
        late = slot >= 4 * width
        if profile in ("stream", "restart"):
            offers[i] = replace(o, due=o.due - wave * 60_000_000)
        name = o.flow.messages[-1].name
        linked = profile == "linked" and (late or slot % width == width // 2)
        group = f"link-{wave}-{o.caller}" if linked else o.key
        routes[o.caller, o.key] = pw.CorrectionRoute(name, group=group, followup=late)
    return offers, routes


def _reconcile(box, queue, bindings, active):
    log = {r["conversation"]: r for r in entries(queue)}
    lost = set()
    for item in box.items():
        if item.status == "ready":
            continue
        require(item.status == "uncertain" and item.action in active, "unexpected held action")
        o = bindings[item.caller, item.action]
        message = o.flow.messages[-1]
        row = log[message.name]
        require(row["selection"] == message.choice and row["stage"] == message.stage, "wrong save")
        lost.add(item.action)
        box.recover(caller=item.caller, action=item.action)
    require(lost and lost == active, "lost pending ticket")
    return lost


def dispatch(queue, path, offers, routes, method, cutoff):
    bindings = {(o.caller, o.key): o for o in offers}
    saved, confirmed, attempts, starts = {}, {}, {}, {}
    passes, restart, active, lost = [], [], set(), set()

    def authorize(caller, key, packet):
        attempts.setdefault(key, []).append(perf_counter_ns() - zero)
        return bindings[caller, key].packet == packet

    def resolve(caller, key):
        starts.setdefault(key, []).append(perf_counter_ns() - zero)
        return bindings[caller, key].action()

    def connect(stack, initial):
        box = stack.enter_context(
            pw.CorrectionOutbox.create(path, authorize, capacity=CAPACITY)
            if initial
            else pw.CorrectionOutbox(path, authorize)
        )
        receiver = stack.enter_context(
            pw.CorrectionReceiver(queue, resolve, capacity=16, per_caller=4)
        )
        driver = box
        if method != "fair":
            driver = pw.CorrectionTurns(
                box, lambda c, a: routes[c, a], limit=METHODS.index(method) - 1
            )
        return box, receiver, driver

    index = full = 0
    with ExitStack() as stack:
        box, receiver, driver = connect(stack, True)
        before = _writes()
        cpu = process_time_ns()
        zero = perf_counter_ns()
        while len(confirmed) < len(offers):
            now = perf_counter_ns() - zero
            require(now < 30_000_000_000, "timed out")
            room = CAPACITY - index + len(confirmed)
            stop = index
            if not room and index < len(offers) and offers[index].due <= now:
                full += 1
            while stop < len(offers) and stop - index < room and offers[stop].due <= now:
                stop += 1
            if stop > index:
                passes.append([now, stop - index])
                _save(box, offers[index:stop], True, saved, zero)
                index = stop
            updates = driver.pump(receiver)
            seen = perf_counter_ns() - zero
            for u in updates:
                require((u.caller, u.action) in bindings and u.action not in confirmed, "wrong key")
                if u.status == "pending":
                    require(u.action not in active, "repeated ticket")
                    active.add(u.action)
                else:
                    require(u.status == "confirmed", "unexpected refusal")
                    active.remove(u.action)
                    expected = "duplicate" if u.action in lost else "recorded"
                    require(u.receipt["outcome"] == expected, "wrong first or retry outcome")
                    confirmed[u.action] = (u, seen)
            if cutoff and not restart and len(attempts) >= cutoff:
                restart.append(seen)
                box.close()
                stack.close()
                queue = pw.CorrectionQueue(queue.path)
                box, receiver, driver = connect(stack, False)
                lost = _reconcile(box, queue, bindings, active)
                active.clear()
                restart.append(perf_counter_ns() - zero)
            pending = index - len(confirmed)
            wait = 250_000 if pending else 0
            if index < len(offers):
                until = offers[index].due - (perf_counter_ns() - zero)
                if until > 0 or pending < CAPACITY:
                    wait = min(until, wait) if pending else until
            if wait > 0:
                sleep(wait / 1_000_000_000)
        require(not active and not box.pending and not receiver.pending, "incomplete drain")
    cpu = process_time_ns() - cpu
    after = _writes()
    costs = dict(
        passes=passes,
        full=full,
        restart=restart,
        cpu_ns=cpu,
        rss_bytes=peak_bytes(),
        write_bytes=None if before is None or after is None else after - before,
        storage_bytes=path.stat().st_size + queue.path.stat().st_size,
    )
    calls, receipts = [], []
    for o in offers:
        update, seen = confirmed[o.key]
        calls.append(
            [
                CALLERS.index(o.caller),
                o.due,
                saved[o.key],
                update.admitted_ns - zero,
                update.finished_ns - zero,
                seen,
                update.receipt["sequence"],
                attempts[o.key],
                starts[o.key],
            ]
        )
        # The audit expects the original decision receipt. A duplicate was checked
        # above and must give that same route and sequence on another replay.
        receipts.append(dict(update.receipt, outcome="recorded"))
    return dict(**costs, calls=calls), receipts


def trial(profile, method, number, *, short=False):
    require(profile in PROFILES and method in METHODS, "unknown trial")
    offers, routes = workload(profile, number, short)
    with TemporaryDirectory() as folder:
        review = Path(folder).resolve() / "review.sqlite"
        path = review.with_name("sender.sqlite")
        queue = prepare(review, offers)
        cutoff = (4 if short else 72) if profile == "restart" else None
        costs, receipts = dispatch(queue, path, offers, routes, method, cutoff)
        with pw.CorrectionOutbox(path, lambda *_: False) as reopened:
            require(not reopened.items(), "undrained sender")
        order = sorted(range(len(offers)), key=lambda i: costs["calls"][i][8][0])
        checks = audit(review, [offers[i] for i in order], [receipts[i] for i in order])
        require(checks["confirmed"] == checks["recovered"] == len(offers), "lost decision")
    return dict(profile=profile, method=method, round=number, **costs, **checks)


def isolated(profile, method, number):
    result = subprocess.run(
        [sys.executable, "-B", "-m", __name__, profile, method, str(number)],
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
    )
    return json.loads(result.stdout)


if __name__ == "__main__":
    print(pw.canonical(trial(sys.argv[1], sys.argv[2], int(sys.argv[3]))))
