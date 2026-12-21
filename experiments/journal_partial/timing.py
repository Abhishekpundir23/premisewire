"""Cost of requesting just the missing writer evidence, including a repeated reply."""

from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path
from platform import python_version
from statistics import median
from time import perf_counter_ns, process_time_ns

from premisewire import Journal, canonical, parse

from ..journal.schedules import reject, require
from ..journal_session import check
from . import estimate, inventory, receive, send

PLAN = "28c4abf219329fcf2d71a12295bd7cf07d08e044b8b8350acf39f94262ee32a1"
HISTORIES = ("empty", "stale", "one", "complete", "fork")
METHODS = ("inline", "partial", "choose")
ORDERS = tuple(
    order
    for i in range(3)
    for rotation in [METHODS[i:] + METHODS[:i]]
    for order in (rotation, rotation[::-1])
)
ROUNDS = 12
WARMUPS = 2


def workload(updates, width, history):
    require(history in HISTORIES, "unknown local history")
    lines = ["wire 1 stage", "source audio ready", "source video ready"]
    for seq in range(1, updates // 2 + 2):
        for agent in ("audio", "video"):
            change = "+ ready" if seq % 2 else f"- {agent}:{seq - 1}"
            evidence = f"{agent} check {seq}".ljust(width, ".")
            lines.append(f'{agent}:{seq} {change} "{evidence}"')
    policy, events = parse("\n".join(lines))
    steps = [dict(kind="commit", events=[e.id]) for e in events]
    opening = Journal(policy, "stage", events[:2], boundaries=steps[:2])
    closing = Journal(policy, "stage", events, boundaries=steps)
    available = [e for e in events if e.agent == "audio"]
    if history == "empty":
        available = []
    elif history == "complete":
        available = list(events)
    elif history == "stale":
        available = available[: 1 + updates // 4]
    elif history == "fork":
        available[-1] = replace(available[-1], evidence="x" * width)
    group = [dict(kind="commit", events=[e.id for e in available])] if available else []
    local = Journal(policy, "archive", available, boundaries=group)
    return opening, closing, local, history == "fork"


def _exchange(method, opening, closing, local, fork):
    if method == "inline":
        return b"", closing.update(opening.pin), None, "inline"
    if method == "estimate":
        request, minimum = estimate(opening, local)
        if minimum <= 0:
            return b"", closing.update(opening.pin), None, "skip"
    else:
        request = inventory(opening, local)
    if fork:
        # The fixture authorizes a separate inline response even on a rejected cursor.
        reject(send, opening, closing, request)
        return request, closing.update(opening.pin), None, "refused"
    frame, suffix = send(opening, closing, request)
    if method == "choose":
        full = closing.update(opening.pin)
        if len(full) <= len(frame) + len(suffix):
            return request, full, None, "smaller-inline"
    return request, frame, suffix, "partial"


def _trial(method, opening, closing, local, fork):
    target = closing.pin

    def apply(journal):
        if suffix is None:
            return journal.apply(frame, target=target)
        return receive(journal, local, frame, suffix, target)

    wall, cpu = perf_counter_ns(), process_time_ns()
    request, frame, suffix, route = _exchange(method, opening, closing, local, fork)
    saved = apply(opening)
    first_cpu = process_time_ns() - cpu
    first_wall = perf_counter_ns() - wall
    replayed = apply(saved)
    total_cpu = process_time_ns() - cpu
    total_wall = perf_counter_ns() - wall
    check(saved, closing)
    check(replayed, closing)
    extra = len(suffix or b"")
    response = len(frame) + extra
    transfer = dict(
        route=route,
        inventory=len(request),
        frame=len(frame),
        suffix=extra,
        first=len(request) + response,
        total=len(request) + 2 * response,
    )
    times = dict(
        first_cpu=first_cpu, first_wall=first_wall, total_cpu=total_cpu, total_wall=total_wall
    )
    return transfer, times


def sweep(updates, width, history, *, exploratory=False, rounds=ROUNDS, warmups=WARMUPS):
    inputs = workload(updates, width, history)
    orders = (("inline", "estimate"), ("estimate", "inline")) if exploratory else ORDERS
    transfers = {}
    samples = []
    for i in range(-warmups, rounds):
        order = orders[i % len(orders)]
        ns = {}
        for method in order:
            transfer, ns[method] = _trial(method, *inputs)
            require(transfers.setdefault(method, transfer) == transfer, "inconsistent byte totals")
        if i >= 0:
            samples.append(dict(order=order, ns=ns))
    medians = {
        name: {
            k: int(median(row["ns"][name][k] for row in samples)) for k in samples[0]["ns"][name]
        }
        for name in orders[0]
    }
    wins = {
        name: {
            k: sum(row["ns"][name][k] < row["ns"]["inline"][k] for row in samples)
            for k in medians[name]
        }
        for name in orders[0][1:]
    }
    return dict(
        updates=updates,
        evidence_bytes=width,
        history=history,
        transfers=transfers,
        median_ns=medians,
        wins=wins,
        samples=samples,
    )


def measure():
    require(
        sha256(Path(__file__).with_name("PLAN.md").read_bytes()).hexdigest() == PLAN, "changed plan"
    )
    cases = list(product((4, 32), (16, 512), HISTORIES))
    return dict(
        plan=PLAN,
        python=python_version(),
        rounds=ROUNDS,
        warmups=WARMUPS,
        cases=[sweep(*args) for args in cases],
        exploratory=[sweep(*args, exploratory=True) for args in cases],
    )


if __name__ == "__main__":
    print(canonical(measure()))
