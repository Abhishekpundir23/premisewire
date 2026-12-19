"""Scale to a full event stream while keeping the answer key explicit."""

from premisewire import Journal, parse

from ..visibility.reference import boundaries
from .schedules import RECEIVER, costs, require


def _case(length, text):
    # Every assertion starts a new proof. Every withdrawal returns the goal to unknown.
    source = ["wire 1 scale", "source qa passed"]
    log = []
    for seq in range(1, length + 1):
        if seq % 2:
            source.append(f'qa:{seq} + passed "{text}"')
            log.append(dict(status="supported", facts=[f"qa:{seq}"]))
        else:
            source.append(f'qa:{seq} - qa:{seq - 1} "{text}"')
            log.append(dict(status="unknown", facts=[]))
    policy, events = parse("\n".join(source))
    bounds = boundaries([(e,) for e in events])
    return policy, events, bounds, log


def scale(length, remaining, text):
    policy, events, bounds, log = _case(length, text)
    start = length - remaining
    prefix = Journal(policy, RECEIVER, events[:start], boundaries=bounds[:start])
    source = Journal(policy, RECEIVER, events, boundaries=bounds)
    whole = source.update()
    delta = source.update(prefix.pin)
    cached = source.update(prefix.pin, cached=True)
    empty = Journal(policy, RECEIVER)
    for reader, wire, cache in (
        (empty, whole, None),
        (prefix, delta, None),
        (prefix, cached, events),
    ):
        result = reader.apply(wire, target=source.pin, cache=cache)
        require(result.events == events and result.boundaries == bounds, "scale changed history")
        report = result.visibility("passed", since=prefix.pin)
        require(report["before"] == log[start - 1]["status"], "scale opening differs")
        statuses = [s["status"] for s in report["steps"]]
        require(statuses == [s["status"] for s in log[start:]], "scale decisions differ")
        require(
            report["findings"]
            == dict(
                changed="yes",
                returned="yes" if remaining > 1 else "no",
                conflict="no",
                evidence_only="no",
            ),
            "scale answers differ",
        )
    return dict(
        events=length,
        new_events=remaining,
        bytes_per_text=len(text.encode()),
        bytes=costs(policy, events[:start], events, log[start:], whole, delta, cached),
    )


def growth():
    return [
        scale(n, r, text)
        for n, r, text in (
            (2, 1, "x"),
            (16, 1, "x"),
            (256, 128, "x"),
            (2048, 1, "x"),
            (2048, 1024, "x"),
            (256, 128, "✓" * 128),
        )
    ]
