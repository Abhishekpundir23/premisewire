"""Exhaustive white-box counts and selected end-to-end reviews for five fixed jobs."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from itertools import product
from pathlib import Path
from subprocess import check_output

from premisewire import canonical, pin_build, review_build, verify_build_review
from premisewire.build_review import _exact, _history

from ..journal.schedules import require
from .cases import capture


def _histories():
    # Zero means the collector has no decisive result for that job yet.
    for slots in product(range(6), repeat=5):
        n = max(slots)
        if not set(range(1, n + 1)) <= set(slots):
            continue
        yield tuple(
            sum(1 << j for j, slot in enumerate(slots) if 0 < slot <= i) for i in range(n + 1)
        )


@cache
def _snapshot(mask):
    return capture("".join(code if mask & (1 << j) else "Q" for j, code in enumerate("FSSSS")))


def _verdict(path):
    # Replay the direct application at every step. The first bit is a failure.
    out = []
    for mask in path:
        value = "refuted" if mask & 1 else "unknown"
        if not out or out[-1] != value:
            out.append(value)
    return tuple(out)


@dataclass
class _Desk:
    samples: list
    mode: str
    traces: set
    verdict: tuple
    checked: object


def _desks(paths):
    for path in paths:
        samples = [_snapshot(mask) for mask in path]
        if len(samples) == 1:
            samples *= 2
        # Active sets strictly grow. Membership of the observed sets in a
        # complete trace is equivalent to being an ordered subsequence.
        options = {other for other in paths if all(step in other for step in path)}
        for mode, traces in (("commits", {path}), ("snapshots", options)):
            verdicts = {_verdict(t) for t in traces}
            require(len(verdicts) == 1, "ambiguous verdict history")
            yield _Desk(samples, mode, traces, verdicts.pop(), _history("left", samples, mode))


def _check(a, b):
    common = len(a.traces & b.traces)
    evidence = (
        "different"
        if not common
        else "same"
        if len(a.traces) == len(b.traces) == 1
        else "uncertain"
    )
    truth = dict(
        verdict="same" if a.verdict == b.verdict else "different",
        evidence=evidence,
        left=len(a.traces),
        right=len(b.traces),
        shared=common,
    )
    require(_exact(a.checked, b.checked) == truth, "count differs from explicit trace sets")
    return truth


def _packet(a, b):
    modes = dict(left_mode=a.mode, right_mode=b.mode)
    expected = pin_build(a.samples, b.samples, **modes)
    review = review_build(a.samples, b.samples, expected=expected)
    require(review["exact"] == _check(a, b), "incorrect public count")
    packet = canonical(review)
    checked = verify_build_review(packet.encode(), a.samples, b.samples, expected=expected)
    require(checked == review, "verification mismatch")
    return [a.samples, b.samples, modes, packet]


def _peer(rows):
    worker = Path(__file__).with_name("count-peer.mjs")
    result = check_output(["node", str(worker)], input=canonical(rows).encode(), timeout=90)
    require(int(result) == len(rows), "incomplete Node replay")


def study():
    grouped = defaultdict(list)
    for path in _histories():
        grouped[path[-1]].append(path)
    desks = [list(_desks(paths)) for paths in grouped.values()]
    all_desks = [d for batch in desks for d in batch]
    require(len(all_desks) == 2164, "incomplete desk enumeration")
    results = Counter()
    for a, b in product(all_desks, repeat=2):
        outcome = _check(a, b)
        results[outcome["evidence"]] += 1
    packets = 0
    digest = sha256()
    pending = []
    for batch in desks:
        for i, a in enumerate(batch):
            # Reverse and rotate within the same final job set.
            row = _packet(a, batch[(3 - i) % len(batch)])
            digest.update(row[-1].encode() + b"\n")
            pending.append(row)
            packets += 1
            if len(pending) == 128:
                _peer(pending)
                pending.clear()
    if pending:
        _peer(pending)
    return dict(
        desks=len(all_desks),
        pairs=results.total(),
        evidence=dict(results),
        packets=packets,
        packet_digest=digest.hexdigest(),
    )


if __name__ == "__main__":
    print(canonical(study()))
