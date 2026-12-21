"""Paired cost of delivering the same partial update with and without prefix reuse."""

import gzip
import random
import string
import zlib
from hashlib import sha256
from itertools import product
from math import floor
from pathlib import Path
from platform import python_version
from statistics import median
from time import perf_counter_ns, process_time_ns

from premisewire import Journal, canonical, parse

from ..journal.schedules import require
from ..journal_partial import inventory, receive, send
from ..journal_session import check

PLAN = "e677253a2910881b99ef887d4473aa1b78788de869b72b6dfd9688a2c733023f"
METHODS = ("inline", "list", "prefix")
ORDERS = tuple(
    order
    for i in range(3)
    for rotation in [METHODS[i:] + METHODS[:i]]
    for order in (rotation, rotation[::-1])
)
OPENINGS = (0, 124, 1020, 2016)
SHAPES = ("tiny", "repeated", "varied")
RATES = (10, 100, 1000)
ROUNDS = 6
WARMUPS = 2


def workload(opening, text):
    require(opening in OPENINGS and text in SHAPES, "unknown prefix workload")
    rng = random.Random(600)
    lines = ["wire 1 stage", "source audio ready", "source video ready"]
    for seq in range(1, (opening + 32) // 2 + 1):
        for agent in ("audio", "video"):
            change = "+ ready" if seq % 2 else f"- {agent}:{seq - 1}"
            shape = "tiny" if seq <= opening // 2 else text
            if shape == "varied":
                evidence = "".join(rng.choices(string.ascii_letters + string.digits, k=512))
            else:
                width = 16 if shape == "tiny" else 512
                evidence = f"{agent} check {seq}".ljust(width, ".")
            lines.append(f'{agent}:{seq} {change} "{evidence}"')
    policy, events = parse("\n".join(lines))
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    before = Journal(policy, "stage", events[:opening], boundaries=cuts[:opening])
    end = Journal(policy, "stage", events, boundaries=cuts)
    rows = tuple(e for e in events if e.agent == "audio")

    def build():
        groups = [dict(kind="commit", events=[e.id for e in rows])]
        return Journal(policy, "archive", rows, boundaries=groups)

    return before, end, build


def _encode(raw, offer):
    if raw and offer:
        zipped = gzip.compress(raw, compresslevel=6, mtime=0)
        if len(zipped) < len(raw):
            return True, zipped
    return False, raw


def _decode(message):
    zipped, payload = message
    return gzip.decompress(payload) if zipped else payload


def _trial(method, before, end, build, local, offer):
    target = end.pin

    def apply(journal, frame, suffix):
        if method == "inline":
            return journal.apply(frame, target=target)
        if method == "list":
            return receive(journal, local, frame, suffix, target)
        return journal.apply_partial(frame, local=local, suffix=suffix, target=target)

    build_cpu = build_wall = 0
    wall, cpu = perf_counter_ns(), process_time_ns()
    if method == "inline":
        request = decoded_request = b""
        sent = (False, b"")
        frame, suffix = end.update(before.pin), b""
    else:
        if local is None:
            local = build()
            build_cpu = process_time_ns() - cpu
            build_wall = perf_counter_ns() - wall
        request = inventory(before, local) if method == "list" else before.inventory(local)
        sent = _encode(request, offer)
        decoded_request = _decode(sent)
        if method == "list":
            frame, suffix = send(before, end, decoded_request)
        else:
            frame, suffix = end.supply(before, decoded_request)

    wire = _encode(frame, offer), _encode(suffix, offer)
    first = _decode(wire[0]), _decode(wire[1])
    saved = apply(before, *first)
    first_cpu = process_time_ns() - cpu
    first_wall = perf_counter_ns() - wall
    # Only the existing encoded response is repeated after a lost acknowledgment.
    second = _decode(wire[0]), _decode(wire[1])
    retry = apply(saved, *second)
    total_cpu = process_time_ns() - cpu
    total_wall = perf_counter_ns() - wall

    require(decoded_request == request and first == second == (frame, suffix), "payload changed")
    require(retry is saved, "retry created another save")
    check(saved, end)
    sizes = [len(m[1]) for m in (sent, *wire)]
    transfer = dict(
        inventory=sizes[0],
        frame=sizes[1],
        suffix=sizes[2],
        first=sum(sizes),
        total=sum(sizes) + sum(sizes[1:]),
    )
    ns = dict(
        build_cpu=build_cpu,
        build_wall=build_wall,
        first_cpu=first_cpu,
        first_wall=first_wall,
        retry_cpu=total_cpu - first_cpu,
        retry_wall=total_wall - first_wall,
        total_cpu=total_cpu,
        total_wall=total_wall,
    )
    return (request, frame, suffix), transfer, ns


def budget(samples, transfers, phase):
    """Signed allowance for extra delay in ns, at each decimal Mbit/s rate."""
    metric = phase + "_wall"
    saved = median(r["ns"]["inline"][metric] - r["ns"]["prefix"][metric] for r in samples)
    delta = transfers["inline"][phase] - transfers["prefix"][phase]
    return {str(rate): floor(saved + delta * 8000 / rate) for rate in RATES}


def sweep(opening, text, cache, gzip, *, rounds=ROUNDS, warmups=WARMUPS):
    require(cache in ("ready", "build"), "unknown cache mode")
    before, end, build = workload(opening, text)
    local = build() if cache == "ready" else None
    transfers = {}
    samples = []
    for i in range(-warmups, rounds):
        order = ORDERS[i % len(ORDERS)]
        messages, ns = {}, {}
        for method in order:
            messages[method], transfer, ns[method] = _trial(method, before, end, build, local, gzip)
            require(transfers.setdefault(method, transfer) == transfer, "byte totals changed")
        require(messages["list"] == messages["prefix"], "partial methods sent different messages")
        require(transfers["list"] == transfers["prefix"], "different partial transfer sizes")
        if i >= 0:
            samples.append(dict(order=order, ns=ns))

    metrics = samples[0]["ns"]["inline"]
    medians = {
        method: {k: int(median(r["ns"][method][k] for r in samples)) for k in metrics}
        for method in METHODS
    }
    wins = {
        method: {
            k: sum(r["ns"]["prefix"][k] < r["ns"][method][k] for r in samples) for k in metrics
        }
        for method in ("inline", "list")
    }
    return dict(
        opening=opening,
        text=text,
        cache=cache,
        gzip=gzip,
        transfers=transfers,
        median_ns=medians,
        wins=wins,
        budget_ns={phase: budget(samples, transfers, phase) for phase in ("first", "total")},
        samples=samples,
    )


def measure():
    plan = Path(__file__).with_name("PLAN.md")
    require(sha256(plan.read_bytes()).hexdigest() == PLAN, "changed measurement plan")
    cases = product(OPENINGS, SHAPES, ("ready", "build"), (False, True))
    return dict(
        plan=PLAN,
        python=python_version(),
        zlib=zlib.ZLIB_RUNTIME_VERSION,
        rounds=ROUNDS,
        warmups=WARMUPS,
        cases=[sweep(*case) for case in cases],
    )


if __name__ == "__main__":
    print(canonical(measure()))
