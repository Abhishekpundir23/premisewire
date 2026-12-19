"""Trace a question across observed messages or every writer-preserving delivery."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from math import prod

from .engine import _atom, _canonical_rules, _dependencies, _graph, _propagate_masks, _status
from .model import Event, Policy, WireError
from .protocol import _Log, canonical

_Snapshot = tuple[Policy, Iterable[Event]]
_MAX_POSITIONS = 4096
_MAX_SUFFIX = 64


def _interval(before, after):
    for item in (before, after):
        if (
            not isinstance(item, tuple)
            or len(item) != 2
            or not isinstance(item[0], Policy)
            or not isinstance(item[1], Iterable)
            or isinstance(item[1], (str, bytes, dict))
        ):
            raise WireError("expected a (policy, events) snapshot")
    old = _Log(*before)
    # Preserve a single-use iterator shared by both snapshots.
    new = _Log(after[0], old.by_id.values() if before[1] is after[1] else after[1])
    if old.pid != new.pid:
        raise WireError("expected the same session, sources and rules")
    new.check_prefix(old.cursor())
    return old, new


def _streams(old, new, order):
    messages = {k: e for k, e in new.by_id.items() if k not in old.by_id}
    if order is not None:
        if not isinstance(order, list) or len(order) != len(messages):
            raise WireError("expected an ordered list of all new event ids")
        offsets = {agent: len(chain) for agent, chain in old.tips.items()}
        stream = []
        for key in order:
            event = messages.pop(key, None) if isinstance(key, str) else None
            if event is None or offsets.get(event.agent, 0) + 1 != event.seq:
                raise WireError("missing, duplicate or out-of-order event id")
            offsets[event.agent] = event.seq
            stream.append(event)
        return [stream]

    writers = defaultdict(list)
    for event in messages.values():
        writers[event.agent].append(event)
    size = prod(len(events) + 1 for events in writers.values())
    if len(messages) > _MAX_SUFFIX or size > _MAX_POSITIONS:
        raise WireError("all orders exceed 64 events or 4096 positions, supply a recorded order")
    return [writers[name] for name in sorted(writers)]


@dataclass(frozen=True)
class _Axis:
    """One position digit. Incrementing it consumes one more message."""

    stream: list[Event]
    stride: int

    def offset(self, position):
        return position // self.stride % (len(self.stream) + 1)


def _layout(streams):
    # In ordered mode a single axis holds the supplied sequence. Otherwise
    # the axes are independent and sorted by writer name for stable witnesses.
    size = 1
    axes = []
    for stream in streams:
        axes.append(_Axis(stream, size))
        size *= len(stream) + 1
    return axes, size


def _arrivals(axes, size):
    # Bit p denotes position p. A sender's digit repeats every 'period' bits.
    # Replicate one run of bits per message, then subtract its withdrawal.
    worlds = (1 << size) - 1
    arrived = {}
    for axis in axes:
        period = (len(axis.stream) + 1) * axis.stride
        repeat = worlds // ((1 << period) - 1)
        for n, event in enumerate(axis.stream, 1):
            start = n * axis.stride
            arrived[event.id] = repeat * ((1 << period) - (1 << start))
    return arrived


def _answers(log, goal, arrived, size):
    """Evaluate all positions. Events absent from arrived predate the window."""
    graph = _graph(_canonical_rules(log.policy))
    inputs = {atom for names in log.policy.sources.values() for atom in names}
    if not isinstance(goal, str) or (goal not in inputs and goal not in graph):
        raise WireError("expected a declared, unsigned goal")
    relevant = _dependencies(goal, graph)
    worlds = (1 << size) - 1

    active = {}
    touched = set()
    for event in log.by_id.values():
        if event.kind == "assert":
            if _atom(event.value) in relevant:
                touched.add(event.id)
                active[event.id] = arrived.get(event.id, worlds)
        elif event.value in active:
            touched.add(event.id)
            active[event.value] &= ~arrived.get(event.id, worlds)

    support = defaultdict(int)
    different = False
    for key, mask in active.items():
        support[log.by_id[key].value] |= mask
        # Compare identity per observation, even if another proof survives.
        if (mask & 1) != (mask >> (size - 1)):
            different = True
    _propagate_masks(graph, support, worlds)
    yes, no = support[goal], support["!" + goal]
    statuses = [_status(bool(yes & (1 << p)), bool(no & (1 << p))) for p in range(size)]
    return statuses, touched, different


@dataclass(frozen=True)
class _Visits:
    seen: frozenset[str]
    returned: bool = False
    evidence_only: bool = False

    def advance(self, old, new, relevant):
        if old == new:
            if relevant and not self.evidence_only:
                return _Visits(self.seen, self.returned, True)
            return self
        return _Visits(self.seen | {new}, self.returned or new in self.seen, self.evidence_only)


def _paths(axes, statuses, touched):
    # Paths that reach the same position with the same visit record have
    # identical future answers. Keep only their count and first writer path.
    pending = defaultdict(dict)
    initial = _Visits(frozenset([statuses[0]]))
    pending[0][initial] = (1, b"")
    for position, current in enumerate(statuses[:-1]):
        paths = pending.pop(position)
        for writer, axis in enumerate(axes):
            index = axis.offset(position)
            if index == len(axis.stream):
                continue
            target = position + axis.stride
            relevant = axis.stream[index].id in touched
            dest = pending[target]
            for visits, (count, path) in paths.items():
                key = visits.advance(current, statuses[target], relevant)
                candidate = path + bytes([writer])
                prior, first = dest.get(key, (0, candidate))
                dest[key] = (prior + count, min(first, candidate))
    return pending[len(statuses) - 1]


def _findings(axes, paths):
    def expand(path):
        indices = [0] * len(axes)
        order = []
        for i in path:
            order.append(axes[i].stream[indices[i]].id)
            indices[i] += 1
        return order

    def answer(test):
        counts = 0
        examples = {}
        for visits, (count, path) in paths.items():
            matches = test(visits)
            if matches:
                counts += count
            examples[matches] = min(examples.get(matches, path), path)
        return {
            "result": "sometimes" if len(examples) == 2 else "always" if counts else "never",
            "count": str(counts),
            "yes": expand(examples[True]) if True in examples else None,
            "no": expand(examples[False]) if False in examples else None,
        }

    return {
        "changed": answer(lambda v: len(v.seen) > 1),
        "returned": answer(lambda v: v.returned),
        "conflict": answer(lambda v: "conflict" in v.seen),
        "evidence_only": answer(lambda v: v.evidence_only),
    }


def trace_changes(
    before: _Snapshot, after: _Snapshot, goal: str, *, order: list[str] | None = None
) -> dict:
    """Report changes along a supplied order or across all possible suffix orders.

    Trust the two snapshots and, when supplied, the separate observation order.
    Each new event is a step. A return includes a return to unknown. Evidence
    uses the same active dependency facts as a goal receipt.
    """
    old, new = _interval(before, after)
    streams = _streams(old, new, order)
    axes, size = _layout(streams)
    statuses, touched, different = _answers(new, goal, _arrivals(axes, size), size)
    paths = _paths(axes, statuses, touched)
    steps = None
    if order is not None:
        steps = []
        for n, event in enumerate(streams[0], 1):
            change = "evidence" if event.id in touched else "none"
            if statuses[n] != statuses[n - 1]:
                change = "verdict"
            steps.append(dict(event=event.id, status=statuses[n], change=change))
    return {
        "format": "premisewire/changes/1",
        "before_snapshot": old.digest(),
        "after_snapshot": new.digest(),
        "goal": goal,
        "mode": "all" if order is None else "ordered",
        "before": statuses[0],
        "after": statuses[-1],
        "events": len(new.by_id) - len(old.by_id),
        "positions": size,
        "orders": str(sum(count for count, _ in paths.values())),
        "evidence_changed": different,
        "steps": steps,
        "findings": _findings(axes, paths),
    }


def verify_changes(
    before: _Snapshot, after: _Snapshot, goal: str, report: dict, *, order: list[str] | None = None
) -> dict:
    """Recompute the complete report using independently supplied inputs."""
    expected = trace_changes(before, after, goal, order=order)
    try:
        # Equality alone confuses 1 with True. Canonicalization alone silently
        # turns tuples into arrays. Require both the shape and the wire value.
        if report == expected and canonical(report) == canonical(expected):
            return expected
    except (TypeError, ValueError, RecursionError):
        pass
    raise WireError("change report does not match the snapshots, question and order")
