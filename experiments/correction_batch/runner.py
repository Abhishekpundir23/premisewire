"""Drive a fair sender on the same schedule with four durable intake strategies."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns, sleep

import premisewire as pw

from ..correction_backlog.runner import peak_bytes
from ..correction_backlog.trace import CALLERS, audit, prepare
from ..correction_outbox.runner import arrivals
from ..journal.schedules import require

METHODS = ("serial-all", "batch-all", "serial-four", "batch-four")
CAPACITY = 64


def _writes():
    try:
        for line in Path("/proc/self/io").read_text().splitlines():
            if line.startswith("write_bytes:"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def _save(box, portion, batched, saved, zero):
    if batched:
        entries = [pw.OutboxEntry(o.packet, caller=o.caller, action=o.key) for o in portion]
        require(pw.enqueue_corrections(box, entries), "unexpected batch refusal")
        stamp = perf_counter_ns() - zero
        for offer in portion:
            saved[offer.key] = stamp
        return 1
    for offer in portion:
        require(
            box.enqueue(offer.packet, caller=offer.caller, action=offer.key),
            "unexpected single refusal",
        )
        saved[offer.key] = perf_counter_ns() - zero
    return len(portion)


def _dispatch(queue, offers, method, path):
    require(method in METHODS, "unknown intake strategy")
    batched = method.startswith("batch-")
    limit = 4 if method.endswith("-four") else CAPACITY
    bindings = {(o.caller, o.key): o for o in offers}
    require(len({o.key for o in offers}) == len(offers), "reused key")
    saved, attempts, starts, confirmed = {}, {}, {}, {}
    passes = []

    def authorize(caller, key, packet):
        require(key not in attempts, "repeated offer")
        attempts[key] = perf_counter_ns() - zero
        return bindings[caller, key].packet == packet

    def resolve(caller, key):
        require(key not in starts, "repeated admission")
        starts[key] = perf_counter_ns() - zero
        return bindings[caller, key].action()

    index = full = commits = 0
    with (
        pw.CorrectionOutbox.create(path, authorize, capacity=CAPACITY) as box,
        pw.CorrectionReceiver(queue, resolve, capacity=16, per_caller=4) as receiver,
    ):
        before = _writes()
        cpu = process_time_ns()
        zero = perf_counter_ns()
        while len(confirmed) < len(offers):
            now = perf_counter_ns() - zero
            require(now < 30_000_000_000, "sender timed out")
            room = CAPACITY - (index - len(confirmed))
            stop = index
            if not room and index < len(offers) and offers[index].due <= now:
                full += 1
            while (
                stop < len(offers) and stop - index < min(room, limit) and offers[stop].due <= now
            ):
                stop += 1
            if stop > index:
                passes.append([now, stop - index])
                commits += _save(box, offers[index:stop], batched, saved, zero)
                index = stop
            updates = box.pump(receiver)
            collected = perf_counter_ns() - zero
            for update in updates:
                require(update.status in ("pending", "confirmed"), "unexpected refusal")
                if update.status == "confirmed":
                    require((update.caller, update.action) in bindings, "wrong caller")
                    require(update.action not in confirmed, "repeated receipt")
                    confirmed[update.action] = (update, collected)
            pending = index - len(confirmed)
            wait = 250_000 if pending else 0
            if index < len(offers):
                until = offers[index].due - (perf_counter_ns() - zero)
                if until > 0 or pending < CAPACITY:
                    wait = min(until, wait) if pending else until
            if wait > 0:
                sleep(wait / 1_000_000_000)
        require(not box.pending and not receiver.pending, "incomplete drain")
    cpu = process_time_ns() - cpu
    after = _writes()
    written = None if before is None or after is None else after - before
    rss = peak_bytes()
    calls, receipts = [], []
    for o in offers:
        update, seen = confirmed[o.key]
        calls.append(
            [
                CALLERS.index(o.caller),
                o.due,
                saved[o.key],
                update.admitted_ns - zero,
                starts[o.key],
                update.finished_ns - zero,
                seen,
                [attempts[o.key]],
            ]
        )
        receipts.append(update.receipt)
    costs = dict(
        calls=calls,
        passes=passes,
        commits=commits,
        full=full,
        cpu_ns=cpu,
        rss_bytes=rss,
        write_bytes=written,
        storage_bytes=path.stat().st_size + queue.path.stat().st_size,
    )
    return costs, receipts


def trial(profile, method, number, *, short=False):
    offers = arrivals(profile, number, short)
    with TemporaryDirectory() as folder:
        review = Path(folder).resolve() / "review.sqlite"
        path = review.with_name("sender.sqlite")
        queue = prepare(review, offers)
        costs, receipts = _dispatch(queue, offers, method, path)
        with pw.CorrectionOutbox(path, lambda *_: False) as reopened:
            require(not reopened.items(), "undrained sender after restart")
        checks = audit(review, offers, receipts)
        require(checks["confirmed"] == checks["recovered"] == len(offers), "lost action")
    return dict(profile=profile, method=method, round=number, **costs, **checks)


def isolated(profile, method, number):
    run = subprocess.run(
        [sys.executable, "-B", "-m", __name__, profile, method, str(number)],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return json.loads(run.stdout)


if __name__ == "__main__":
    print(pw.canonical(trial(sys.argv[1], sys.argv[2], int(sys.argv[3]))))
