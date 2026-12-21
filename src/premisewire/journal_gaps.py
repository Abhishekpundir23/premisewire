"""Compare all allowed completions of two partial publication histories."""

from collections import defaultdict
from itertools import islice, product

from .changes import _answers, _arrivals, _layout
from .engine import _atom, _canonical_rules, _dependencies, _graph
from .journal import Journal
from .journal_brief import _citations
from .journal_comparison import compare_journals
from .model import WireError
from .protocol import canonical

MAX_GAP_ANALYSIS = 1 << 20
_MAX_SCHEDULES = 256


def _paths(axes, end, start=0):
    """Every next save advances a nonempty selection of writer prefixes."""
    if start == end:
        yield ()
        return
    before = tuple(a.offset(start) for a in axes)
    ranges = [range(i, len(a.stream) + 1) for a, i in zip(axes, before, strict=True)]
    for after in product(*ranges):
        if after == before:
            continue
        stop = sum(a.stride * i for a, i in zip(axes, after, strict=True))
        ids = tuple(
            e.id for a, i, j in zip(axes, before, after, strict=True) for e in a.stream[i:j]
        )
        for tail in _paths(axes, end, stop):
            yield ((stop, ids), *tail)


def _plan(desk, needed):
    """Keep one grid per gap. Only its endpoints connect to adjacent groups."""
    index = desk._log.by_id

    def relevant(event):
        claim = event if event.kind == "assert" else index[event.value]
        return _atom(claim.value) in needed

    blocks = []
    count = 1
    for step in desk._steps:
        events = [e for e in step.events if relevant(e)]
        if not events:
            continue
        if step.kind == "commit" or len(events) == 1:
            ids = tuple(e.id for e in events)
            # Only the closing position (bit one) contains these events.
            blocks.append((1, dict.fromkeys(ids, 0b10), [((1, ids),)]))
            continue
        # Even a fixed ordering permits a cut or a join at each adjacency.
        # Bound depth and grid size before allocating axes or enumerating paths.
        budget = _MAX_SCHEDULES // count
        if len(events) > budget.bit_length():
            return None, []
        streams = defaultdict(list)
        for e in events:
            streams[e.agent].append(e)
        axes, size = _layout(streams.values())
        paths = list(islice(_paths(axes, size - 1), budget + 1))
        if len(paths) > budget:
            return None, []
        count *= len(paths)
        blocks.append((size - 1, _arrivals(axes, size), paths))
    return count, blocks


def _statuses(desk, goal, blocks):
    # The first bit in each local grid reuses the previous closing bit.
    # Every event stays delivered in all later grids, even when retracted.
    size = 1 + sum(end for end, _, _ in blocks)
    arrived = {}
    offset = 0
    for end, masks, _ in blocks:
        later = (1 << size) - (1 << (offset + end + 1))
        for key, mask in masks.items():
            arrived[key] = (mask << offset) | later
        offset += end
    statuses, _, _ = _answers(desk._log, goal, arrived, size)
    return statuses


def _traces(desk, goal, needed, blocks):
    """Evaluate each prefix once and combine changes across gap boundaries."""
    index = desk._log.by_id
    statuses = _statuses(desk, goal, blocks)
    offset = 0
    segments = []
    for end, _, paths in blocks:
        variants = []
        for path in paths:
            facts, states = [], []
            before = statuses[offset]
            for stop, ids in path:
                after = statuses[offset + stop]
                if before != after:
                    states.append(after)
                before = after
                # From empty, matching deltas exactly reconstruct matching active sets.
                cites = _citations(desk, needed, ids)
                added = tuple((k, index[k].value, index[k].evidence) for k in cites["added"])
                removed = tuple(row["id"] for row in cites["withdrawn"])
                if added or removed:
                    facts.append((added, removed))
            variants.append((facts, states))
        segments.append(variants)
        offset += end

    evidence, verdict = set(), set()
    for schedule in product(*segments):
        evidence.add(tuple(change for facts, _ in schedule for change in facts))
        verdict.add(tuple(change for _, states in schedule for change in states))
    return evidence, verdict


def _compare(a, b):
    shared = len(a & b)
    if not shared:
        result = "different"
    elif len(a) == len(b) == 1:
        result = "same"
    else:
        result = "uncertain"
    return dict(result=result, left=len(a), right=len(b), shared=shared)


def analyze_gaps(
    left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> dict:
    """Refine a comparison only when all relevant publication schedules fit."""
    observed = compare_journals(
        left, right, goal, left_target=left_target, right_target=right_target
    )
    needed = _dependencies(goal, _graph(_canonical_rules(left._log.policy)))
    a, x = _plan(left, needed)
    b, y = _plan(right, needed)
    report = dict(
        format="premisewire/journal-gaps/1",
        observed=observed,
        limit=_MAX_SCHEDULES,
        schedules=dict(left=a, right=b),
    )
    if a is None or b is None:
        for axis in ("evidence", "verdict"):
            report[axis] = dict(result=observed[axis]["result"], left=None, right=None, shared=None)
    else:
        facts_a, states_a = _traces(left, goal, needed, x)
        facts_b, states_b = _traces(right, goal, needed, y)
        report["evidence"] = _compare(facts_a, facts_b)
        report["verdict"] = _compare(states_a, states_b)
    return report


def verify_gap_analysis(
    data: bytes, left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> dict:
    """Verify exact bytes against independently pinned journals and an unsigned goal."""
    if type(data) is not bytes or len(data) > MAX_GAP_ANALYSIS:
        raise WireError("expected a journal gap analysis of at most 1 MiB")
    report = analyze_gaps(left, right, goal, left_target=left_target, right_target=right_target)
    if canonical(report).encode() != data:
        raise WireError("gap analysis differs from verified journal histories")
    return report


def render_gap_analysis(
    data: bytes, left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> str:
    """Show the checked observations separately from conclusions about possible saves."""
    report = verify_gap_analysis(
        data, left, right, goal, left_target=left_target, right_target=right_target
    )
    observed = report["observed"]
    lines = [f"Gap analysis for {goal}"]
    for side, count in report["schedules"].items():
        desk = observed[side]
        gaps = desk["gaps"]
        note = "No recorded gaps."
        if gaps:
            steps = ", ".join(map(str, gaps))
            note = f"Gap at step {steps}." if len(gaps) == 1 else f"Gaps at steps {steps}."
        amount = str(count) if count is not None else f"more than {report['limit']}"
        lines.append(
            f"{side.title()} desk {desk['receiver']} has {amount} possible "
            f"schedule{'s' if count != 1 else ''} for this goal. {note}"
        )
    if None in report["schedules"].values():
        lines.append("Schedule limit exceeded. Only the recorded comparison applies.")
    labels = {"same": "the same", "different": "different", "uncertain": "uncertain"}
    findings = {
        "same": "Every permitted pair agrees.",
        "different": "No permitted pair agrees.",
        "uncertain": "Some permitted pairs agree and others disagree.",
    }
    for axis in ("verdict", "evidence"):
        row = report[axis]
        original = labels[observed[axis]["result"]]
        lines.append(f"{axis.title()} history was {original} in the recorded comparison.")
        if row["shared"] is not None:
            lines.append(
                f"  {findings[row['result']]} Distinct histories include "
                f"{row['left']} on the left, {row['right']} on the right "
                f"and {row['shared']} in common."
            )
    return "\n".join(lines)
