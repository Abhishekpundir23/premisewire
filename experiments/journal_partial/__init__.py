"""Experiment with three existing encodings. No session or network transport.

Each argument of type Journal is a checked local object. Only the request and
response parts cross the link. Authenticate sender, writer scope, receiver and
target separately. Never turn an invalid response into a silent inline retry.
"""

from premisewire import Event, Journal, WireError, canonical
from premisewire.binary import _decode, _pack_log
from premisewire.protocol import MAX_EVENTS, MAX_PACKET, decode


def _same_policy(first, second):
    if type(first) is not Journal or type(second) is not Journal:
        raise WireError("expected two checked journals")
    if first._log.pid != second._log.pid:
        raise WireError("different journal policies")


def _ahead(opening, cursor, local):
    # Compare the last common tip per writer, even for a shorter local history.
    # Separate publications at the other desk have no bearing on this decision.
    ahead = {}
    for writer, chain in local._log.tips.items():
        n = cursor[writer][0] if writer in cursor else 0
        common = min(n, len(chain))
        if common and opening._log.tips[writer][common - 1] != chain[common - 1]:
            raise WireError("competing local writer history")
        if len(chain) > n:
            ahead[writer] = [len(chain), chain[-1]]
    if sum(tip[0] for tip in (cursor | ahead).values()) > MAX_EVENTS:
        raise WireError("combined history exceeds journal limit")
    return ahead


def inventory(opening: Journal, local: Journal) -> bytes:
    """Offer only progress beyond the reviewer's own checked writer tips."""
    _same_policy(opening, local)
    return canonical(_ahead(opening, opening._log.cursor(), local)).encode()


def estimate(opening: Journal, local: Journal) -> tuple[bytes, int]:
    """Inventory and a lower bound on byte savings for a compatible first delivery.

    Count only the evidence the reviewer can supply. Charge the full request
    and a PWB1 header, all possible writer groups and every known starting tip,
    even if the sender ultimately needs no second packet.
    """
    _same_policy(opening, local)
    prior = opening._log.cursor()
    ahead = _ahead(opening, prior, local)
    request = canonical(ahead).encode()
    supplied = 0
    for writer, (n, _) in ahead.items():
        start = prior[writer][0] if writer in prior else 0
        for i in range(start + 1, n + 1):
            event = local._log.by_id[f"{writer}:{i}"]
            supplied += 4 + len(event.evidence.encode())
    overhead = 69 + 32 * len(prior | ahead) + 5 * len(opening._log.policy.sources)
    return request, supplied - len(request) - overhead


def _suffix(closing, base):
    # An empty bytes object represents the absence of a second message.
    if closing._log.cursor() == base:
        return b""
    return _pack_log(closing._log, base)


def send(opening: Journal, closing: Journal, request: bytes) -> tuple[bytes, bytes]:
    """Return the receiver's PWC1 update and, only if needed, a PWB1 suffix."""
    _same_policy(opening, closing)
    if not isinstance(request, bytes) or len(request) > 8192:
        raise WireError("expected a bounded inventory")
    ahead = decode(request)
    closing._log.check_prefix(ahead)
    base = opening._log.cursor()
    if canonical(ahead).encode() != request or any(
        w in base and tip[0] <= base[w][0] for w, tip in ahead.items()
    ):
        raise WireError("expected canonical advancing writer tips")
    # update requires the exact opening in this receiver's publication chain.
    return closing.update(opening.pin, cached=True), _suffix(closing, base | ahead)


def _prior_cursor(saved, pin):
    # Recover only the writer counts at an earlier pin for a lost reply. Look
    # up the corresponding checked tips without replaying the saved evidence.
    index = saved._position(pin)
    cursor = saved._log.cursor()
    for group in saved._steps[index:]:
        for event in group.events:
            cursor[event.agent][0] -= 1
    return {w: [n, saved._log.tips[w][n - 1]] for w, (n, _) in cursor.items() if n}


def receive(saved: Journal, local: Journal, frame: bytes, suffix: bytes, target: str) -> Journal:
    """Verify both parts atomically, including a retry with the original local snapshot."""
    _same_policy(saved, local)
    if (
        not isinstance(frame, bytes)
        or not 36 <= len(frame) <= 36 + MAX_EVENTS
        or not frame.startswith(b"PWC1")
        or not isinstance(suffix, bytes)
        or len(suffix) > MAX_PACKET
    ):
        raise WireError("expected a cached journal update and optional binary suffix")
    pin = frame[4:36].hex()
    if pin != saved.pin and target != saved.pin:
        raise WireError("stale opening")
    prior = _prior_cursor(saved, pin)
    base = prior | _ahead(saved, prior, local)
    if saved.pin == target:
        # A replay must match both original parts. Reconstruct the expected
        # suffix from the committed data, rejecting divergent or surplus tips.
        if _suffix(saved, base) != suffix:
            raise WireError("retry evidence differs")
        return saved.apply(frame, target=target, cache=saved)

    if not suffix and base == local._log.cursor():
        return saved.apply(frame, target=target, cache=local)

    rows = list(saved.events)
    rows.extend(e for e in local.events if e.agent not in prior or e.seq > prior[e.agent][0])
    if suffix:
        packet = _decode(saved._log.policy, suffix)
        if packet["base"] != base or not packet["events"]:
            raise WireError("expected just the missing evidence")
        rows.extend(Event(**row) for row in packet["events"])

    # Journal.apply validates every event and the complete cache, enforces the
    # receiver's exact groupings and target, and leaves saved unchanged.
    result = saved.apply(frame, target=target, cache=rows)
    if suffix and _suffix(result, base) != suffix:
        raise WireError("different binary evidence or closing digest")
    return result
