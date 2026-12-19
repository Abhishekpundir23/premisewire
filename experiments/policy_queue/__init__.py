"""Exercise the same handoffs in both directions across Python and Node.js."""

import subprocess
from collections import Counter
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.policy_queue import offer_queue, verify_queue
from premisewire.protocol import decode

from ..interval.corpus import cases
from .fixtures import direct, request

_SHAPES = ((1, 1), (4, 1), (16, 4), (32, 8))
_DENY_AT = {"before": 1, "during": 3, "policy": 3, "final": 7}
_STALE = ("rerun", "reorder", "restored", "edited")


def _plans():
    for case in cases():
        if case.split != "test" or case.grant != "both":
            continue
        for size, count in _SHAPES:
            yield case, size, count, "aligned"
        if case.scenario == "recovered1":
            for race in (*_DENY_AT, *_STALE):
                yield case, 16, 4, race


def _trial(case, size, count, scenario):
    host, files = request(case, size, count)
    sender = host
    original = case.feed
    switch = _DENY_AT.get(scenario)
    changed = {"grant": "none"}
    if scenario == "rerun":
        original = build_feed(case_id=host["case"], samples=case.feed["samples"][:1])
        sender = dict(host, expected=original["digest"])
    elif scenario == "restored":
        host = dict(host, epoch=host["epoch"] + 1)
    elif scenario == "reorder":
        host = dict(host, questions=list(reversed(host["questions"])))
    elif scenario == "policy":
        items = host["questions"].copy()
        items[0] = dict(items[0], policy="0" * 64)
        changed = dict(host, questions=items)
    stamp = offer_queue(lambda: sender, lambda: original, files.__getitem__)
    if stamp is None or len(stamp) != 32:
        raise ValueError("expected a valid sender stamp")
    data = dict(
        sender=sender,
        original=original,
        host=host,
        feed=case.feed,
        files={k: v.decode("ascii") for k, v in files.items()},
        switch=switch,
        changed=changed,
        stamp=stamp.hex(),
        edit=scenario == "edited",
    )
    outcome = "checked" if scenario == "aligned" else "deny" if switch else "reject"
    expected = dict(
        outcome=outcome,
        decision=direct(case, host, files) if outcome == "checked" else None,
        reads=dict(
            authority=switch or count + 3,
            feed=int(switch != 1),
            policy=min(count, max(0, (switch or count + 3) - 2)),
        ),
    )
    return data, expected


def _receive(data, stamp):
    reads = dict(authority=0, feed=0, policy=0)

    def authority():
        reads["authority"] += 1
        if data["switch"] and reads["authority"] >= data["switch"]:
            return data["changed"]
        return data["host"]

    def feed():
        reads["feed"] += 1
        return data["feed"]

    def policy(pin):
        reads["policy"] += 1
        return data["files"][pin].encode("ascii")

    if data["edit"]:
        stamp = bytes([stamp[0] ^ 1]) + stamp[1:]
    try:
        result = verify_queue(stamp, authority, feed, policy)
    except WireError as exc:
        if str(exc) != "queue delivery differs":
            raise
        return dict(outcome="reject", decision=None, reads=reads)
    denied = result == {"action": "deny"}
    return dict(outcome=result["action"], decision=None if denied else result, reads=reads)


def study():
    """Count each paired trial once. Require identical stamps, decisions and read counts."""
    plans = list(_plans())
    trials = [_trial(*plan) for plan in plans]
    worker = Path(__file__).with_name("worker.mjs")
    replies = decode(
        subprocess.run(
            ["node", str(worker)],
            input=canonical([data for data, _ in trials]).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=60,
        ).stdout
    )
    rows = []
    for plan, (data, expected), reply in zip(plans, trials, replies, strict=True):
        case, size, count, scenario = plan
        stamp = bytes.fromhex(reply["stamp"])
        actual = _receive(data, stamp)
        if reply["stamp"] != data["stamp"] or reply["receipt"] != expected or actual != expected:
            raise ValueError(f"queue disagrees for {case.key} {size} {scenario}")
        rows.append(
            dict(
                key=case.key,
                scenario=scenario,
                size=size,
                policies=count,
                bytes=len(stamp),
                **actual,
            )
        )
    return dict(
        histories=len({r["key"] for r in rows}),
        counts=dict(Counter(r["outcome"] for r in rows)),
        rows=rows,
    )
