"""Compare independent readers on every writer prefix of a shipment review."""

from dataclasses import asdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from subprocess import run

from premisewire import Journal, canonical, cursor, pack, parse
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from ..journal_session import check
from . import estimate, inventory, receive, send

SOURCE = """wire 1 shipment
source billing paid
source freight scanned
source dock blocked
rule ready dispatch <- paid & scanned
rule hold !dispatch <- blocked
billing:1 + paid "Order 841"
freight:1 + scanned "Lyon 🚚"
dock:1 + blocked "Bay 3 occupied"
dock:2 - dock:1 "Ramp cleared"
billing:2 + paid "Second copy"
"""
FINDINGS = {"separate": "yes", "atomic": "no", "gap": "unknown"}


def shipment(mode):
    policy, events = parse(SOURCE)
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    if mode != "separate":
        cuts[2:4] = [dict(kind="gap" if mode == "gap" else "commit", events=["dock:1", "dock:2"])]
    opening = Journal(policy, "ramp", events[:2], boundaries=cuts[:2])
    closing = Journal(policy, "ramp", events, boundaries=cuts)
    return policy, opening, closing


def archive(policy, events):
    groups = [dict(kind="commit", events=[e.id for e in events])] if events else []
    return Journal(policy, "warehouse", events, boundaries=groups)


def delivery(policy, opening, closing, local):
    """Generate both sides of a fixture from independent local journal objects."""
    request, minimum = estimate(opening, local)
    require(request == inventory(opening, local), "estimate changed the request")
    frame, suffix = send(opening, closing, request)
    first = receive(opening, local, frame, suffix, closing.pin)
    check(first, closing)
    retry = receive(first, local, frame, suffix, closing.pin)
    require(retry is first, "retry wrote another save")
    reject(receive, opening, local, frame, suffix, local.pin)
    reject(receive, first, local, frame, suffix, local.pin)
    # Check PWB1 against a full pack from the public API, including opening
    # writers that the warehouse has never seen.
    known = cursor(policy, opening.events) | decode(request)
    expected = b""
    if known != cursor(policy, closing.events):
        expected = pack(policy, closing.events, known)
    require(expected == suffix, "noncanonical evidence transfer")
    full = closing.update(opening.pin)
    require(opening.apply(full, target=closing.pin).update() == first.update(), "inline differs")
    require(minimum <= len(full) - len(request + frame + suffix), "optimistic estimate")
    return dict(
        policy=asdict(policy),
        receiver=opening.receiver,
        local_receiver=local.receiver,
        opening=opening.update().hex(),
        local=local.update().hex(),
        closing=closing.update().hex(),
        opening_pin=opening.pin,
        local_pin=local.pin,
        target=closing.pin,
        request=request.hex(),
        frame=frame.hex(),
        suffix=suffix.hex(),
        minimum=minimum,
    )


def peers(messages):
    """Receive messages and a full reconstruction back from the JavaScript peer."""
    script = Path(__file__).with_name("peer.mjs")
    response = run(
        ["node", str(script)], input=canonical(messages).encode(), capture_output=True, timeout=90
    )
    if response.returncode:
        raise ValueError(response.stderr[:1600].decode(errors="replace"))
    replies = decode(response.stdout)
    for row, reply in zip(messages, replies, strict=True):
        expected = {key: row[key] for key in ("request", "frame", "suffix", "minimum")}
        require(reply == dict(expected, inline=row["closing"]), "peer responses differ")


def study():
    messages = []
    counts = {key: 0 for key in FINDINGS}
    for mode, verdict in FINDINGS.items():
        policy, opening, closing = shipment(mode)
        report = closing.visibility("dispatch", since=opening.pin)
        require(report["findings"]["conflict"] == verdict, "unexpected dispatch history")
        for lengths in product(range(3), range(3), range(2)):
            prefix = dict(zip(sorted(policy.sources), lengths, strict=True))
            events = [e for e in closing.events if e.seq <= prefix[e.agent]]
            local = archive(policy, events)
            for saved in (Journal(policy, "ramp"), opening, closing):
                messages.append(delivery(policy, saved, closing, local))
                counts[mode] += 1
    peers(messages)
    return dict(
        cases=counts,
        conflicts=FINDINGS,
        exchanges=len(messages),
        with_suffix=sum(bool(m["suffix"]) for m in messages),
        digest=sha256(canonical(messages).encode()).hexdigest(),
    )
