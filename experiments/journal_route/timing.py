"""Run the fixed receiver policy with imposed transfer and round-trip delays."""

import zlib
from hashlib import sha256
from pathlib import Path
from platform import python_version
from statistics import median
from time import perf_counter_ns, process_time_ns, sleep

from premisewire import canonical

from ..journal.schedules import reject, require
from ..journal_prefix.timing import _decode, _encode
from ..journal_session import check
from . import PLAN, PROFILES, SELECTOR, accept, frozen, reply
from .cases import cases
from .select import choose

METHODS = ("inline", "ask", "choose")
ORDERS = tuple(
    order
    for i in range(3)
    for rotation in [METHODS[i:] + METHODS[:i]]
    for order in (rotation, rotation[::-1])
)
WARMUPS = 2
FIXTURES = "2bf5a0f88f8e333d3db317fbc0301e4fe6ff6b55c5a2bf7c7a59a5c73e87e795"


def _request(method, opening, local, profile):
    if method == "choose":
        return choose(opening, local, **profile).request
    if method == "ask" and local is not None:
        return opening.inventory(local)
    return b""


def _wait(ns):
    start = perf_counter_ns()
    sleep(ns / 1_000_000_000)
    return perf_counter_ns() - start


def _trial(case, method, profile):
    opening, local, end = case.opening, case.local, case.end
    target, rate, extra = end.pin, profile["mbps"], profile["delay_us"]
    wait = 0
    wall, cpu = perf_counter_ns(), process_time_ns()
    request = _request(method, opening, local, profile)
    selected = perf_counter_ns() - wall
    sent = _encode(request, True)
    if request:
        wait += _wait(len(sent[1]) * 8000 // rate)
        if extra:
            wait += _wait(extra * 1000)
    arrived = _decode(sent)
    response = reply(opening, end, arrived)
    frame, suffix = (_encode(part, True) for part in response)
    wait += _wait((len(frame[1]) + len(suffix[1])) * 8000 // rate)
    received = _decode(frame), _decode(suffix)
    saved = accept(opening, local, request, received, target)
    cpu = process_time_ns() - cpu
    wall = perf_counter_ns() - wall

    require(request == arrived and response == received, "wire bytes changed")
    check(saved, end)
    sizes = dict(request=len(sent[1]), frame=len(frame[1]), suffix=len(suffix[1]))
    sizes["total"] = sum(sizes.values())
    return sizes, dict(wall=wall, cpu=cpu, wait=wait, select=selected)


def failures(case, method, profile):
    """Two separate faults. Count every message that crossed before each stop."""
    opening, local, other = case.opening, case.local, case.alternate
    target = case.end.pin

    def size(data):
        return len(_encode(data, True)[1])

    request = _request(method, opening, local, profile)
    wrong = reply(opening, other, request)
    for reader in opening, case.end:
        reject(accept, reader, local, request, wrong, target)

    # A different scenario supplies a local copy through the rival withdrawal.
    # If the chosen route sends a request, the publisher must stop immediately.
    fork = _request(method, opening, other, profile)
    if fork:
        reject(case.end.supply, opening, fork)
    response = sum(map(size, wrong))
    return dict(
        rejected=size(request) + response,
        rejected_retry=response,
        abandoned=size(fork),
    )


def sweep(case, profile):
    samples, transfers = [], {}
    for index in range(-WARMUPS, len(ORDERS)):
        order = ORDERS[index]
        ns = {}
        for method in order:
            sizes, ns[method] = _trial(case, method, profile)
            require(transfers.setdefault(method, sizes) == sizes, "inconsistent message sizes")
        if index >= 0:
            samples.append(dict(order=order, ns=ns))
    decision = choose(case.opening, case.local, **profile)
    same = "inline" if decision.route == "inline" else "ask"
    require(transfers["choose"] == transfers[same], "unexpected delivery route")
    return dict(
        name=case.name,
        available=case.local is not None,
        **profile,
        route=decision.route,
        credit=decision.credit,
        overhead=decision.overhead,
        delay=decision.delay,
        transfers=transfers,
        samples=samples,
        failures={m: failures(case, m, profile) for m in METHODS},
    )


def difference(row, baseline, metric="wall", candidate="choose"):
    """Positive values mean the candidate saved time relative to the baseline."""
    return median(s["ns"][baseline][metric] - s["ns"][candidate][metric] for s in row["samples"])


def summarize(rows):
    def comparison(baseline):
        elapsed = {r["name"]: difference(r, baseline) for r in rows}
        worst = min(elapsed, key=elapsed.get)
        return dict(
            faster=sum(n > 0 for n in elapsed.values()),
            median_ns=median(elapsed.values()),
            worst=worst,
            worst_ns=elapsed[worst],
            cpu_ns=median(difference(r, baseline, "cpu") for r in rows),
        )

    def ask_faster(r):
        return r["available"] and difference(r, "inline", candidate="ask") > 0

    return dict(
        requests=sum(r["route"] == "partial" for r in rows),
        vs_inline=comparison("inline"),
        vs_ask=comparison("ask"),
        missed=sum(ask_faster(r) and r["route"] == "inline" for r in rows),
        bytes={m: sum(r["transfers"][m]["total"] for r in rows) for m in METHODS},
        selection_ns=median(
            median(s["ns"]["choose"]["select"] for s in r["samples"]) for r in rows
        ),
        aborted=sum(r["failures"]["choose"]["abandoned"] > 0 for r in rows),
    )


def measure():
    frozen()
    raw = Path(__file__).with_name("cases.py").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == FIXTURES, "changed workload")
    held = list(cases())
    require(len(held) == 18 and sum(c.local is None for c in held) == 2, "wrong workload")
    results, summary = [], []
    for profile in PROFILES:
        rows = [sweep(case, profile) for case in held]
        results.extend(rows)
        summary.append(dict(**profile, **summarize(rows)))
    return dict(
        plan=PLAN,
        selector=SELECTOR,
        fixtures=FIXTURES,
        python=python_version(),
        zlib=zlib.ZLIB_RUNTIME_VERSION,
        warmups=WARMUPS,
        cases=results,
        summary=summary,
    )


if __name__ == "__main__":
    print(canonical(measure()))
