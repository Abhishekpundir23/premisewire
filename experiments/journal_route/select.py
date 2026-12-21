"""Receiver-side experiment. Only disclose inventory with host authorization."""

from dataclasses import dataclass

from premisewire import Journal, WireError


@dataclass(frozen=True)
class Choice:
    """All three estimates are in bytes. The request is empty on inline delivery."""

    route: str
    request: bytes
    credit: int
    overhead: int
    delay: int


def choose(opening: Journal, local: Journal | None, *, mbps: int, delay_us: int) -> Choice:
    """Estimate reuse before contacting the sender. Fail closed on conflicting history."""
    if type(opening) is not Journal:
        raise WireError("expected a checked opening journal")
    if type(mbps) is not int or not 1 <= mbps <= 10_000:
        raise WireError("expected a rate of 1 to 10000 Mbit/s")
    if type(delay_us) is not int or not 0 <= delay_us <= 10_000_000:
        raise WireError("expected 0 to 10000000 microseconds of additional delay")
    delay = (mbps * (delay_us + 150) + 7) // 8
    if local is None:
        return Choice("inline", b"", 0, 0, delay)
    request = opening.inventory(local)
    if request == b"{}":
        return Choice("inline", b"", 0, 0, delay)

    prior, other = opening._log.tips, local._log.tips
    overhead = (
        len(request)
        + 69
        + 5 * len(opening._log.policy.sources)
        + 32 * len(prior.keys() | other.keys())
    )
    samples = set()
    for writer, tips in other.items():
        for seq in range(len(prior.get(writer, ())) + 1, len(tips) + 1):
            raw = local._log.by_id[f"{writer}:{seq}"].evidence.encode()
            for start in range(0, len(raw) - 63, 64):
                samples.add(raw[start + 24 : start + 40])
    credit = 32 * len(samples)
    if credit > overhead + delay:
        return Choice("partial", request, credit, overhead, delay)
    return Choice("inline", b"", credit, overhead, delay)
