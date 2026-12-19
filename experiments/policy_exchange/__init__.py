"""Compare two independent local services, in each direction, with one owner."""

import subprocess
from base64 import b64decode, b64encode
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.interval_policy import KINDS, offer_interval, verify_interval
from premisewire.protocol import decode

from .scenarios import decide, lookup, scenarios

ROOT = Path(__file__).resolve().parents[2]
GOAL = "review.required"
ARMS = ("local", "direct", "literal", *KINDS)
PINS = {
    "v1": "4ff8320659678050cc7b249891ee9f020154c2c4306eb1e6d62f393ad29ca2ca",
    "v2": "11d9add7f90c502474da7eae68f6daa8250f954d1e14cf8104d776661676841b",
}


def _line(obj):
    return (canonical(obj) + "\n").encode()


def _rules():
    files = {v: (ROOT / "examples" / "policies" / f"{v}.pw").read_bytes() for v in PINS}
    for name, raw in files.items():
        if sha256(raw).hexdigest() != PINS[name]:
            raise ValueError("the study requires both pinned rule sets")
    return files


def _host(d):
    if d.grant != "both":
        return dict(grant=d.grant)
    return dict(
        caseId=d.feed["case"],
        expected=d.feed["digest"],
        opening=d.opening,
        grant=d.grant,
        policyDigest=PINS[d.version],
        goal=GOAL,
    )


def _kwargs(h):
    return dict(
        case_id=h["caseId"],
        expected=h["expected"],
        opening=h["opening"],
        grant=h["grant"],
        policy_digest=h["policyDigest"],
        goal=h["goal"],
    )


def _literal(d):
    return _line(
        dict(
            case=d.feed["case"],
            digest=d.feed["digest"],
            offset=d.opening["revision"],
            policy=PINS[d.version],
            goal=GOAL,
            status=decide(lookup(d.feed, d.opening), d.version),
        )
    )


def _request(d):
    return _line(dict(case=d.feed["case"], opening=d.opening["digest"], goal=GOAL))


def _send(d, kind, rules):
    if d.grant != "both":
        return None
    if kind == "direct":
        return _request(d)
    if kind == "digest":
        return sha256(_literal(d)).digest()
    if kind == "literal":
        return _literal(d)
    return offer_interval(d.feed, rules[d.version], kind, **_kwargs(_host(d)))


def _receive(d, kind, message, rules):
    if d.grant != "both":
        return "denied"
    if kind == "direct":
        if _request(d) != message:
            raise ValueError("misrouted lookup")
        return decide(lookup(d.feed, d.opening), d.version)
    if kind in ("literal", "digest"):
        computed = _literal(d)
        expected = computed if kind == "literal" else sha256(computed).digest()
        return decode(computed)["status"] if expected == message else "stale"
    try:
        return verify_interval(message, d.feed, rules[d.version], kind, **_kwargs(_host(d)))[
            "status"
        ]
    except WireError as exc:
        if str(exc) != "interval delivery differs":
            raise
        return "stale"


def _node(jobs, *, timing=False):
    result = subprocess.run(
        ["node", Path(__file__).with_name("worker.mjs"), *(["--timing"] if timing else [])],
        input=_line(jobs),
        stdout=subprocess.PIPE,
        check=True,
        timeout=90,
    )
    rows = decode(result.stdout)
    if type(rows) is not list or len(rows) != len(jobs):
        raise ValueError("wrong batch length")
    return rows


def _sender_host(d):
    if d.grant != "both":
        return {"grant": d.grant}
    return dict(caseId=d.feed["case"], opening=d.opening["digest"], goal=GOAL, grant="both")


def _job(d, kind, rules, message=None):
    desk = dict(host=_sender_host(d) if kind == "direct" and message is None else _host(d))
    if d.grant == "both":
        if kind != "direct" or message is not None:
            desk.update(feed=d.feed, version=d.version)
        if kind in KINDS:
            desk.update(policy=rules[d.version].decode("ascii"))
    job = dict(desk=desk, kind=kind)
    if message is not None:
        job.update(message=b64encode(message).decode("ascii"))
    return job


def _view(d):
    row = dict(version=d.version, grant=d.grant, truth={}, status="denied", steps=[])
    if d.grant == "both":
        steps = [
            None if s is None else dict(attempt=s["attempt"], status=s["status"])
            for s in d.feed["samples"][d.opening["revision"] - 1 :]
        ]
        row.update(truth=d.truth, status=d.status, steps=steps)
    return row


def _outcome(trial):
    sent, live = trial.sent, trial.live
    if sent.grant != "both":
        return "withheld"
    if live.grant != "both":
        return "denied"
    return "accepted" if _host(sent) == _host(live) else "stale"


def _charge(desk, cost, side, *, request=False):
    h = _sender_host(desk) if request else _host(desk)
    cost["inputs"] += len(_line(h))
    if desk.grant == "both" and not request:
        cost["inputs"] += len(_line(desk.feed))
        cost[side] += 1


def study():
    """All reported costs are for a single direction. Both directions must agree."""
    rules = _rules()
    trials = scenarios()
    rows = []
    costs = {k: dict(inputs=0, payload=0, total=0, sender=0, receiver=0) for k in (*ARMS, "digest")}
    # Distribute each approved policy once to each service, then reuse it.
    for kind in KINDS:
        costs[kind]["inputs"] += 2 * sum(map(len, rules.values()))
    send_jobs, receive_jobs, bindings = [], [], []
    for trial in trials:
        sent, live = trial.sent, trial.live
        outcome = _outcome(trial)
        row = dict(
            key=trial.key,
            scenario=trial.scenario,
            sent=_view(sent),
            live=_view(live if outcome != "withheld" else replace(live, grant="none")),
            outcome=outcome,
            bytes={"local": 0},
        )
        rows.append(row)
        # All controls start with the same permission check for the originating request.
        _charge(sent, costs["local"], "sender", request=True)
        if sent.grant == "both":
            _charge(live, costs["local"], "receiver")
            if (
                live.grant == "both"
                and decide(lookup(live.feed, live.opening), live.version) != live.status
            ):
                raise ValueError("single-owner lookup disagrees")
        for kind in (*ARMS[1:], "digest"):
            cost = costs[kind]
            _charge(sent, cost, "sender", request=kind == "direct")
            message = _send(sent, kind, rules)
            send_jobs.append(_job(sent, kind, rules))
            bindings.append((trial, kind, message))
            row["bytes"][kind] = 0 if message is None else len(message)
            if message is not None:
                _charge(live, cost, "receiver")
                cost["payload"] += len(message)
                receive_jobs.append(_job(live, kind, rules, message))
    node_sent = _node(send_jobs)
    node_results = iter(_node(receive_jobs))
    for (trial, kind, packet), other in zip(bindings, node_sent, strict=True):
        remote = None if other is None else b64decode(other, validate=True)
        if packet != remote or (packet is None) != (trial.sent.grant != "both"):
            raise ValueError(f"sender disagreement on {trial.key} {kind}")
        if remote is None:
            continue
        expected = _outcome(trial)
        if expected == "accepted" or (kind == "direct" and expected == "stale"):
            expected = trial.live.status
        if next(node_results) != expected or _receive(trial.live, kind, remote, rules) != expected:
            raise ValueError(f"recipient disagreement on {trial.key} {kind}")
    for cost in costs.values():
        cost["total"] = cost["inputs"] + cost["payload"]
    return dict(
        rows=rows,
        rules={v: b.decode("ascii") for v, b in rules.items()},
        digest_control=costs.pop("digest"),
        cost=costs,
        counts=dict(Counter(r["outcome"] for r in rows)),
    )
