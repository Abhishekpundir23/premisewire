"""Decisions visible at a receiver's commit boundaries."""

from collections import defaultdict
from dataclasses import dataclass

from .changes import _MAX_POSITIONS, _answers, _arrivals, _interval, _layout, _Snapshot, _streams
from .model import Event, WireError
from .protocol import canonical

_MAX_INTERIOR = 8192


@dataclass(frozen=True)
class _Span:
    kind: str
    events: list[Event]
    start: int
    end: int
    limited: bool


def _groups(old, new, boundaries):
    count = len(new.by_id) - len(old.by_id)
    if not isinstance(boundaries, list) or len(boundaries) > count:
        raise WireError("expected a list of commit or gap boundaries")
    order = []
    for row in boundaries:
        if not (
            isinstance(row, dict)
            and set(row) == {"kind", "events"}
            and row["kind"] in ("commit", "gap")
            and isinstance(row["events"], list)
            and 0 < len(row["events"]) <= count - len(order)
        ):
            raise WireError("invalid boundary, expected a commit or gap with new event ids")
        order.extend(row["events"])
    # Validate once over the flattened suffix, including writers whose
    # opening positions are nonzero. Only then reorder independent events.
    (stream,) = _streams(old, new, order)
    offset = 0
    for row in boundaries:
        stop = offset + len(row["events"])
        yield row["kind"], sorted(stream[offset:stop], key=lambda e: (e.agent, e.seq))
        offset = stop


def _positions(groups):
    """Join local prefix grids at their shared endpoints.

    All messages of a group are absent at its start and present at its end.
    Intermediate bits represent hypothetical deliveries. They never contribute
    to the findings about recorded commits.
    """
    spans = []
    remaining = _MAX_INTERIOR
    start = 0
    local = {}
    for kind, events in groups:
        writers = defaultdict(list)
        for e in events:
            writers[e.agent].append(e)
        axes, size = _layout(writers.values())
        limited = size > _MAX_POSITIONS or size - 2 > remaining
        if limited:
            size = 2
        else:
            remaining -= size - 2
            local.update(_arrivals(axes, size))
        end = start + size - 1
        spans.append(_Span(kind, events, start, end, limited))
        start = end

    # Align each local grid and keep every event present in later groups.
    worlds = (1 << (start + 1)) - 1
    for span in spans:
        tail = worlds ^ ((1 << span.end) - 1)
        for event in span.events:
            local[event.id] = (local.get(event.id, 0) << span.start) | tail
    return spans, local, start + 1


def _step(log, span, statuses, touched):
    # Each assertion has a unique identity. Only a withdrawal of that exact
    # assertion in the same group cancels its effect on the receipt facts.
    toggles = set()
    for event in span.events:
        log.append(event)
        if event.id in touched:
            key = event.id if event.kind == "assert" else event.value
            toggles.symmetric_difference_update((key,))
    change = "evidence" if toggles else "none"
    if statuses[span.start] != statuses[span.end]:
        change = "verdict"
    interior = None if span.limited else sorted(set(statuses[span.start + 1 : span.end]))
    return dict(
        kind=span.kind,
        events=[e.id for e in span.events],
        snapshot=log.digest(),
        status=statuses[span.end],
        change=change,
        interior=interior,
    )


def trace_visibility(
    before: _Snapshot, after: _Snapshot, goal: str, *, boundaries: list[dict]
) -> dict:
    """Replay trusted atomic commits and gaps between two known snapshots.

    Gaps preserve both observed endpoints. Unsupported negative findings become
    unknown. The optional interior of each step describes single-message
    alternatives and never implies a reader could see inside a transaction.
    """
    old, new = _interval(before, after)
    opening = old.digest()
    spans, arrived, size = _positions(_groups(old, new, boundaries))
    statuses, touched, different = _answers(new, goal, arrived, size)
    steps = [_step(old, span, statuses, touched) for span in spans]

    complete = all(step["kind"] == "commit" for step in steps)
    previous = statuses[0]
    seen = {previous}
    returned = False
    for step in steps:
        current = step["status"]
        if current != previous and current in seen:
            returned = True
        seen.add(current)
        previous = current

    def finding(observed):
        return "yes" if observed else "no" if complete else "unknown"

    return dict(
        format="premisewire/visibility/1",
        before_snapshot=opening,
        after_snapshot=new.digest(),
        goal=goal,
        before=statuses[0],
        after=statuses[-1],
        events=len(arrived),
        complete=complete,
        evidence_changed=different,
        steps=steps,
        findings=dict(
            changed=finding(len(seen) > 1),
            returned=finding(returned),
            conflict=finding("conflict" in seen),
            evidence_only=finding(
                any(s["kind"] == "commit" and s["change"] == "evidence" for s in steps)
            ),
        ),
    )


def verify_visibility(
    before: _Snapshot, after: _Snapshot, goal: str, report: dict, *, boundaries: list[dict]
) -> dict:
    """Recompute the report from the receiver's independently trusted inputs."""
    expected = trace_visibility(before, after, goal, boundaries=boundaries)
    try:
        if report == expected and canonical(report) == canonical(expected):
            return expected
    except (TypeError, ValueError, RecursionError):
        pass
    raise WireError("visibility report does not match the snapshots, question and boundaries")
