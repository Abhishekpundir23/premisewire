"""Check receiver choices, exact wire bytes and correction handling in two languages."""

from dataclasses import asdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from subprocess import run

from premisewire import Watch, canonical
from premisewire.protocol import decode

from ..journal.schedules import reject, require
from ..journal_session import check
from .cases import cases
from .select import choose

PROFILES = tuple(dict(mbps=rate, delay_us=delay) for rate, delay in product((10, 100), (0, 2000)))
PLAN = "df2236f8e7ba03e154d2c7f2a26127ce49163051d7320c3ea17a4c9c4dcd1a19"
SELECTOR = "ab50503223274878435aad1daab9c4631b77d5fbe1e2b5a0ae50ce7a4e80cca9"


def frozen():
    for path, expected in (("PLAN.md", PLAN), ("select.py", SELECTOR)):
        raw = Path(__file__).with_name(path).read_bytes().replace(b"\r\n", b"\n")
        require(sha256(raw).hexdigest() == expected, f"changed {path}")


def reply(opening, end, request):
    if request:
        return end.supply(opening, request)
    return end.update(opening.pin), b""


def accept(saved, local, request, response, target):
    frame, suffix = response
    if request:
        return saved.apply_partial(frame, local=local, suffix=suffix, target=target)
    require(not suffix, "inline reply with an extra packet")
    return saved.apply(frame, target=target)


def exchange(policy, opening, end, local, alternate=None):
    choices = [choose(opening, local, **p) for p in PROFILES]
    actual = []
    for decision in choices:
        request = decision.request
        frame, suffix = reply(opening, end, request)
        require(bool(request) == (decision.route == "partial"), "wrong route")
        saved = accept(opening, local, request, (frame, suffix), end.pin)
        check(saved, end)
        again = accept(saved, local, request, (frame, suffix), end.pin)
        require(again is saved, "a retry wrote another save")
        if alternate is not None:
            wrong = reply(opening, alternate, request)
            for receiver in opening, saved:
                reject(accept, receiver, local, request, wrong, end.pin)
        info = asdict(decision)
        info.update(request=request.hex(), frame=frame.hex(), suffix=suffix.hex())
        actual.append(info)
    row = dict(
        policy=asdict(policy),
        receiver=opening.receiver,
        opening=opening.update().hex(),
        since=opening.pin,
        local_receiver=local.receiver if local else None,
        local=local.update().hex() if local else None,
        local_pin=local.pin if local else None,
        end=end.update().hex(),
        target=end.pin,
        alternate=alternate.update().hex() if alternate else None,
        other_target=alternate.pin if alternate else None,
        profiles=PROFILES,
    )
    return row, actual


def peers(pairs):
    worker = Path(__file__).with_name("peer.mjs")
    response = run(
        ["node", str(worker)],
        input=canonical([row for row, _ in pairs]).encode(),
        capture_output=True,
        timeout=90,
    )
    if response.returncode:
        raise ValueError(response.stderr[:1200].decode(errors="replace"))
    require(
        decode(response.stdout) == [a for _, a in pairs], "peer disagreed with choices or bytes"
    )


def study():
    frozen()
    pairs, decisions = [], {}
    for case in cases():
        opening, end, other = case.opening, case.end, case.alternate
        watch = Watch(opening, [case.goal])
        statuses = {
            watch.follow(j, target=j.pin)[1]["answers"][case.goal]["after"] for j in (end, other)
        }
        require(statuses == {"supported", "refuted"}, "expected competing decisions")
        item = exchange(opening._log.policy, opening, end, case.local, other)
        pairs.append(item)
        require(case.name not in decisions, "duplicate history")
        decisions[case.name] = [a["route"] for a in item[1]]
        # A local journal containing the rival correction must be refused by
        # the supplier. The receiver cannot know about this fork in advance.
        reject(end.supply, opening, opening.inventory(other))
    peers(pairs)
    n = len(pairs) * len(PROFILES)
    return dict(
        profiles=PROFILES,
        routes=decisions,
        deliveries=n,
        retries=n,
        competing_refusals=2 * n,
        sender_refusals=len(pairs),
        digest=sha256(canonical(pairs).encode()).hexdigest(),
    )
