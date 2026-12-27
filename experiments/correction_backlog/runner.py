"""Offer work on a clock independent of completions. Isolate peak RSS in a fresh process."""

import multiprocessing
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns, sleep

import premisewire as pw

from ..journal.schedules import require
from .trace import CALLERS, METHODS, audit, prepare, submit, trace


def peak_bytes():
    if sys.platform not in ("linux", "darwin"):
        return None
    import resource

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == "darwin" else rss * 1024


def dispatch(queue, offers, method):
    require(method in METHODS, "unknown method")
    bindings = {(o.caller, o.key): o for o in offers}
    require(len(bindings) == len(offers), "reused action")
    starts = {}

    def resolve(caller, key):
        starts[key] = perf_counter_ns()
        return bindings[caller, key].action()

    def execute(offer, ready):
        if ready is None:
            ready = resolve(offer.caller, offer.key)
        else:
            starts[offer.key] = perf_counter_ns()
        receipt = submit(queue, offer.packet, ready)
        return receipt, perf_counter_ns()

    tickets = []
    with ExitStack() as stack:
        if method == "receiver":
            desk = stack.enter_context(
                pw.CorrectionReceiver(queue, resolve, capacity=16, per_caller=4)
            )
        else:
            count = 4 if method == "direct" else 1
            lanes = [stack.enter_context(ThreadPoolExecutor(max_workers=1)) for _ in range(count)]
            for lane in lanes:
                lane.submit(lambda: None).result()
        scripts = [o.action() if method == "scripted" else None for o in offers]
        cpu = process_time_ns()
        zero = perf_counter_ns()
        for offer, script in zip(offers, scripts, strict=True):
            remaining = zero + offer.due - perf_counter_ns()
            if remaining > 0:
                sleep(remaining / 1_000_000_000)
            if method == "receiver":
                ticket = desk.offer(offer.packet, caller=offer.caller, action=offer.key)
                tickets.append((None if ticket is None else ticket.admitted_ns, ticket))
            else:
                lane = lanes[CALLERS.index(offer.caller) % len(lanes)]
                tickets.append((perf_counter_ns(), lane.submit(execute, offer, script)))
    cpu = process_time_ns() - cpu
    rss = peak_bytes()
    calls, receipts = [], []
    for offer, (admitted, ticket) in zip(offers, tickets, strict=True):
        caller = CALLERS.index(offer.caller)
        if ticket is None:
            calls.append([caller, offer.due, None, None, None])
            receipts.append(None)
            continue
        if method == "receiver":
            receipt, finish = ticket.result(0), ticket.finished_ns
        else:
            receipt, finish = ticket.result(0)
        receipts.append(receipt)
        calls.append([caller, offer.due, admitted - zero, starts[offer.key] - zero, finish - zero])
    return dict(calls=calls, cpu_ns=cpu, rss_bytes=rss), receipts


def trial(profile, method, number, *, short=False):
    offers = trace(profile, number, short)
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "review.sqlite"
        queue = prepare(path, offers)
        costs, replies = dispatch(queue, offers, method)
        checks = audit(path, offers, replies)
    return dict(profile=profile, method=method, round=number, **costs, **checks)


def _worker(pipe, *args):
    with pipe:
        pipe.send(trial(*args))


def isolated(*args):
    ctx = multiprocessing.get_context("spawn")
    reader, sender = ctx.Pipe(duplex=False)
    with reader, sender:
        child = ctx.Process(target=_worker, args=(sender, *args))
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
