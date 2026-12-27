"""Send identical arrivals through the previous direct reference and three durable senders."""

import multiprocessing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns, sleep

import premisewire as pw

from ..correction_backlog.runner import dispatch, peak_bytes
from ..correction_backlog.trace import CALLERS, audit, prepare, trace
from ..journal.schedules import require

METHODS = ("direct", "immediate", "backoff", "fair")
PROFILES = ("paced", "burst", "followup")


def arrivals(profile, number, short=False):
    if profile != "followup":
        return trace(profile, number, short)
    offers = trace("burst", number, short)
    front = 2 if short else 7
    for i, offer in enumerate(offers):
        group, slot = divmod(i, 12 if short else 36)
        late = slot >= front * 4
        position = (slot - front * 4) // (1 if short else 2) if late else slot // front
        caller = CALLERS[(position + group + 6 * (number - 1)) % 4]
        offers[i] = replace(offer, caller=caller, due=offer.due + 5_000_000 * late)
    return offers


def direct(queue, offers):
    costs, receipts = dispatch(queue, offers, "direct")
    costs["calls"] = [
        [caller, due, None, admit, start, finish, finish, [admit]]
        for caller, due, admit, start, finish in costs["calls"]
    ]
    return dict(**costs, full=0), receipts


def send(queue, offers, method, path):
    bindings = {(o.caller, o.key): o for o in offers}
    attempts = {o.key: [] for o in offers}
    require(len(bindings) == len(attempts) == len(offers), "repeated action key")
    starts, saved, confirmed = {}, {}, {}

    def authorize(caller, key, packet):
        attempts[key].append(perf_counter_ns() - zero)
        return bindings[caller, key].packet == packet

    def resolve(caller, key):
        require(key not in starts, "repeated admission")
        starts[key] = perf_counter_ns() - zero
        return bindings[caller, key].action()

    full = busy = index = 0
    with (
        pw.CorrectionOutbox.create(path, authorize, capacity=64, policy=method) as box,
        pw.CorrectionReceiver(queue, resolve, capacity=16, per_caller=4) as receiver,
    ):
        cpu = process_time_ns()
        zero = perf_counter_ns()
        while len(confirmed) < len(offers):
            now = perf_counter_ns() - zero
            require(now < 30_000_000_000, "sender timed out")
            while index < len(offers) and offers[index].due <= now:
                offer = offers[index]
                if not box.enqueue(offer.packet, caller=offer.caller, action=offer.key):
                    full += 1
                    break
                saved[offer.key] = perf_counter_ns() - zero
                index += 1
            updates = box.pump(receiver)
            collected = perf_counter_ns() - zero
            for update in updates:
                require(update.status in ("pending", "busy", "confirmed"), "delivery refused")
                busy += update.status == "busy"
                if update.status == "confirmed":
                    require((update.caller, update.action) in bindings, "misrouted result")
                    require(update.action not in confirmed, "repeated confirmation")
                    confirmed[update.action] = (update, collected)
            pending = index - len(confirmed)
            wait = 250_000 if pending else 0
            if index < len(offers):
                until = offers[index].due - (perf_counter_ns() - zero)
                if until > 0 or pending < 64:
                    wait = min(wait, until) if pending else until
            if wait > 0:
                sleep(wait / 1_000_000_000)
        require(not box.pending and not receiver.pending, "incomplete drain")
    cpu = process_time_ns() - cpu
    rss = peak_bytes()
    require(sum(map(len, attempts.values())) == len(offers) + busy, "lost offer")
    calls, receipts = [], []
    for o in offers:
        result, seen = confirmed[o.key]
        receipts.append(result.receipt)
        calls.append(
            [
                CALLERS.index(o.caller),
                o.due,
                saved[o.key],
                result.admitted_ns - zero,
                starts[o.key],
                result.finished_ns - zero,
                seen,
                attempts[o.key],
            ]
        )
    return dict(calls=calls, cpu_ns=cpu, rss_bytes=rss, full=full), receipts


def trial(profile, method, number, *, short=False):
    offers = arrivals(profile, number, short)
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        path = root / "review.sqlite"
        queue = prepare(path, offers)
        if method == "direct":
            costs, receipts = direct(queue, offers)
        else:
            costs, receipts = send(queue, offers, method, root / "sender.sqlite")
        checks = audit(path, offers, receipts)
        require(checks["confirmed"] == checks["recovered"] == len(offers), "lost confirmation")
    return dict(
        profile=profile,
        method=method,
        round=number,
        **costs,
        confirmed=checks["confirmed"],
        recovered=checks["recovered"],
    )


def _worker(pipe, args):
    with pipe:
        pipe.send(trial(*args))


def isolated(*args):
    ctx = multiprocessing.get_context("spawn")
    reader, sender = ctx.Pipe(duplex=False)
    with reader, sender:
        child = ctx.Process(target=_worker, args=(sender, args))
        child.start()
        sender.close()
        try:
            require(reader.poll(60), "trial timed out")
            result = reader.recv()
            child.join(10)
            require(child.exitcode == 0, "trial failed")
            return result
        finally:
            if child.is_alive():
                child.kill()
                child.join()
            child.close()
