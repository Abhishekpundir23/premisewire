"""Measure synchronous local callers. Each private connection carries one request at a time."""

import multiprocessing
from contextlib import ExitStack
from multiprocessing.connection import wait
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

import premisewire as pw
from premisewire.protocol import decode

from ..journal.schedules import require
from .workload import METHODS, WORKERS, audit, entries, prepare, schedule

_TIMEOUT = 60


def serve(queue, clients):
    """Service one message per ready pipe per pass. The host knows each script separately."""
    pending = dict.fromkeys(clients, 0)
    while pending:
        ready = wait(list(pending), timeout=_TIMEOUT)
        require(ready, "writer timed out")
        for pipe in ready:
            index = pending[pipe]
            job = clients[pipe][index]
            packet = pipe.recv_bytes(1024)
            try:
                result = job.submit(queue, "single", packet)
            except pw.WireError:
                pipe.send_bytes(b"")
            else:
                pipe.send_bytes(pw.canonical(result).encode())
            if index + 1 == len(clients[pipe]):
                del pending[pipe]
            else:
                pending[pipe] += 1


def forward(pipe, data):
    pipe.send_bytes(data)
    require(pipe.poll(_TIMEOUT), "missing writer response")
    response = pipe.recv_bytes(1024)
    if not response:
        raise pw.WireError("writer refused submission")
    return decode(response)


def _client(path, method, jobs, barrier, pipe, report):
    with pipe, report:
        queue = pw.CorrectionQueue(path)
        receipts, samples = [], []
        barrier.wait(timeout=_TIMEOUT)
        cpu = process_time_ns()
        for job in jobs:
            packet = job.message.envelope
            start = perf_counter_ns()
            if not samples:
                first = start
            if method == "single":
                receipt = forward(pipe, packet)
            else:
                receipt = job.submit(queue, method, packet)
            finish = perf_counter_ns()
            samples.append(finish - start)
            receipts.append(receipt)
        used = process_time_ns() - cpu
        # Keep result serialization and teardown out of every client's timed region.
        barrier.wait(timeout=_TIMEOUT)
        report.send((first, finish, used, samples, receipts))


def _stop(process):
    if process.is_alive():
        process.kill()
    process.join(timeout=5)
    process.close()


def run_clients(queue, method, streams):
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(WORKERS + 1)
    processes, reports, clients = [], [], {}
    with ExitStack() as stack:
        for jobs in streams:
            host, worker = ctx.Pipe()
            clients[stack.enter_context(host)] = jobs
            reader, sender = ctx.Pipe(duplex=False)
            reports.append(stack.enter_context(reader))
            with worker, sender:
                process = ctx.Process(
                    target=_client, args=(queue.path, method, jobs, barrier, worker, sender)
                )
                process.start()
                processes.append(process)
                stack.callback(_stop, process)
        barrier.wait(timeout=_TIMEOUT)
        writer_cpu = 0
        if method == "single":
            before = process_time_ns()
            serve(queue, clients)
            writer_cpu = process_time_ns() - before
        barrier.wait(timeout=_TIMEOUT)
        logs = []
        for reader, process in zip(reports, processes, strict=True):
            require(reader.poll(_TIMEOUT), "missing worker report")
            logs.append(reader.recv())
            process.join(timeout=_TIMEOUT)
            require(process.exitcode == 0, "worker failed")
    starts, ends, cpu, samples, receipts = zip(*logs, strict=True)
    return dict(
        elapsed_ns=max(ends) - min(starts), cpu_ns=sum(cpu) + writer_cpu, samples_ns=list(samples)
    ), receipts


def trial(workload, method, round_number, flows):
    require(method in METHODS, "unknown method")
    openings, streams = schedule(workload, round_number, flows)
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "review.sqlite"
        queue = prepare(path, workload, openings)
        before = entries(queue)
        timing, receipts = run_clients(queue, method, streams)
        size = path.stat().st_size
        if workload == "replay":
            require(entries(queue) == before, "changed preloaded decisions")
        checks = audit(path, method, workload, openings, streams, receipts)
        return dict(
            workload=workload, method=method, round=round_number, bytes=size, **timing, **checks
        )
