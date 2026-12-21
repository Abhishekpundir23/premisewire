"""Matched deliveries and refusals for two independently implemented readers."""

from dataclasses import asdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from subprocess import run

from examples import journal_prefix_demo as bookstore
from premisewire import Journal, Watch, canonical, parse
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from ..journal_partial import receive
from ..journal_partial.replay import FINDINGS, archive, delivery, shipment
from ..journal_session import check


def _flip(data, i):
    return data[:i] + bytes([data[i] ^ 1]) + data[i + 1 :]


def exchange(policy, opening, closing, local):
    """Verify both Python readers and send the exact same fixtures to Node.js."""
    row = delivery(policy, opening, closing, local)
    request = opening.inventory(local)
    frame, suffix = closing.supply(opening, request)
    for key, value in (("request", request), ("frame", frame), ("suffix", suffix)):
        require(value.hex() == row[key], f"different {key}")
    target = closing.pin
    saved = opening.apply_partial(frame, local=local, suffix=suffix, target=target)
    check(saved, closing)
    retry = saved.apply_partial(frame, local=local, suffix=suffix, target=target)
    require(retry is saved, "a retry wrote another save")
    faults = [
        (local, frame, suffix, local.pin),
        (local, _flip(frame, 4), suffix, target),
        (local, frame[:-1], suffix, target),
        (local, frame, suffix + b"!", target),
    ]
    if suffix:
        faults.extend(
            [
                (local, frame, _flip(suffix, 36), target),
                (local, frame, b"", target),
                (closing, frame, suffix, target),
            ]
        )
    for journal in (opening, saved):
        for other, part, packet, pin in faults:
            reject(receive, journal, other, part, packet, pin)
            reject(journal.apply_partial, part, local=other, suffix=packet, target=pin)
    return dict(row, refusals=2 * len(faults))


def _book():
    data = bookstore.run()
    policy, _ = parse(data["source"])
    opening = Journal(policy, data["receiver"]).apply(
        bytes.fromhex(data["opening"]), target=data["since"]
    )
    local = Journal(policy, data["local_receiver"]).apply(
        bytes.fromhex(data["local"]), target=data["local_pin"]
    )
    frame = bytes.fromhex(data["frame"])
    watch = Watch(opening, ["pickup"])
    for case in data["cases"].values():
        packet = bytes.fromhex(case["suffix"])
        legacy = receive(opening, local, frame, packet, case["pin"])
        saved = opening.apply_partial(frame, local=local, suffix=packet, target=case["pin"])
        check(saved, legacy)
        require(watch.follow(saved, target=case["pin"])[1] == case["report"], "pickup differs")
        if not case["accepted"]:
            reject(receive, opening, local, frame, packet, data["target"])
    return dict(data, policy=asdict(policy))


def peers(rows, *, pickup=None):
    worker = Path(__file__).with_name("peer.mjs")
    response = run(
        ["node", str(worker)],
        input=canonical(dict(rows=rows, pickup=pickup)).encode(),
        capture_output=True,
        timeout=90,
    )
    if response.returncode:
        raise ValueError(response.stderr[:1600].decode(errors="replace"))
    results = decode(response.stdout)
    for row, value in zip(rows, results, strict=True):
        expected = {k: row[k] for k in ("frame", "request", "suffix", "refusals")}
        require(value == dict(expected, inline=row["closing"]), "wire readers disagree")


def study():
    rows = []
    for mode, verdict in FINDINGS.items():
        policy, opening, closing = shipment(mode)
        report = closing.visibility("dispatch", since=opening.pin)
        require(report["findings"]["conflict"] == verdict, "dispatch verdict differs")
        for lengths in product(range(3), range(3), range(2)):
            prefix = dict(zip(sorted(policy.sources), lengths, strict=True))
            local = archive(policy, [e for e in closing.events if e.seq <= prefix[e.agent]])
            for saved in (Journal(policy, "ramp"), opening, closing):
                rows.append(exchange(policy, saved, closing, local))
    pickup = _book()
    peers(rows, pickup=pickup)
    return dict(
        deliveries=len(rows),
        with_suffix=sum(bool(r["suffix"]) for r in rows),
        refusals_per_reader=sum(r["refusals"] for r in rows),
        pickup={key: case["accepted"] for key, case in pickup["cases"].items()},
        digest=sha256(canonical([rows, pickup]).encode()).hexdigest(),
    )
