"""Compare independently pinned desks without aligning their clocks or merging their logs."""

from copy import deepcopy
from itertools import zip_longest

from .journal import Journal
from .journal_brief import _citations
from .model import WireError
from .protocol import _hash, canonical
from .watch import Watch

MAX_COMPARISON = 1 << 20


def _inventory(left, right):
    """Distinguish absence from incompatible histories, including changed chain pointers."""
    a, b = left._log.by_id, right._log.by_id

    def summary(keys):
        def order(key):
            agent, seq = key.split(":")
            return agent, int(seq)

        return dict(count=len(keys), first=min(keys, key=order, default=None))

    return dict(
        left_only=summary(a.keys() - b.keys()),
        right_only=summary(b.keys() - a.keys()),
        forks=summary({key for key in a.keys() & b.keys() if a[key] != b[key]}),
    )


def _publications(left, right):
    for at, (a, b) in enumerate(zip_longest(left.boundaries, right.boundaries), 1):
        if a != b:
            return dict(at=at, left=a, right=b)
    return None


def _timeline(journal, goal, target):
    watch, report = Watch.replay(journal, [goal], target=target)
    status = report["answers"][goal]["before"]
    inputs = watch._plan.inputs[goal]
    index = journal._log.by_id
    gaps, evidence, verdicts = [], [], []
    for at, step in enumerate(report["steps"], 1):
        if step["kind"] == "gap":
            gaps.append(at)
        notice = step["changes"].get(goal)
        if notice is None:
            continue
        cites = _citations(journal, inputs, step["events"])
        after = notice["status"]
        witness = dict(at=at, kind=step["kind"], before=status, after=after, **cites)
        # Both histories start empty. Until the first difference, equal net edits
        # imply equal active facts. Avoid copying every active fact at each save.
        additions = [(k, index[k].value, index[k].evidence) for k in cites["added"]]
        removals = [row["id"] for row in cites["withdrawn"]]
        evidence.append(((additions, removals), witness))
        if status != after:
            verdicts.append((after, witness))
        status = after
    desk = dict(
        receiver=journal.receiver,
        target=target,
        steps=len(report["steps"]),
        events=report["events"],
        gaps=gaps,
        after=status,
        receipt=_hash(watch.receipt(goal)),
    )
    return desk, evidence, verdicts


def _compare(left, right, gap, closing_differs):
    first = None
    for index, (a, b) in enumerate(zip_longest(left, right), 1):
        if a is None or b is None or a[0] != b[0]:
            first = dict(
                index=index, left=deepcopy(a[1]) if a else None, right=deepcopy(b[1]) if b else None
            )
            break
    # Missing saves can change the alignment of the observed sequences.
    # A different closing value is decisive even with incomplete history.
    if gap and not closing_differs:
        result = "uncertain"
    else:
        result = "different" if first or closing_differs else "same"
    return dict(result=result, first=first)


def compare_journals(
    left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> dict:
    """Locate the first difference in each recorded sequence for one unsigned goal."""
    if type(left) is not Journal or type(right) is not Journal:
        raise WireError("expected two checked journals")
    if (
        type(left_target) is not str
        or type(right_target) is not str
        or left.pin != left_target
        or right.pin != right_target
    ):
        raise WireError("journal does not match the trusted target")
    if left._log.pid != right._log.pid:
        raise WireError("journals must have the same policy")
    a, facts_a, states_a = _timeline(left, goal, left_target)
    b, facts_b, states_b = _timeline(right, goal, right_target)
    gap = bool(a["gaps"] or b["gaps"])
    return dict(
        format="premisewire/journal-comparison/1",
        policy=left._log.pid,
        goal=goal,
        left=a,
        right=b,
        records=_inventory(left, right),
        publication=_publications(left, right),
        evidence=_compare(facts_a, facts_b, gap, a["receipt"] != b["receipt"]),
        verdict=_compare(states_a, states_b, gap, a["after"] != b["after"]),
    )


def verify_comparison(
    data: bytes, left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> dict:
    """Return the local calculation only when the supplied bytes agree exactly."""
    if type(data) is not bytes or len(data) > MAX_COMPARISON:
        raise WireError("expected a journal comparison of at most 1 MiB")
    result = compare_journals(left, right, goal, left_target=left_target, right_target=right_target)
    if canonical(result).encode() != data:
        raise WireError("comparison differs from verified journal histories")
    return result


def _describe(side, row):
    if row is None:
        return f"  {side} has no corresponding recorded change."
    label = "gap endpoint" if row["kind"] == "gap" else "save"
    note = f"  {side} {label} {row['at']}"
    if row["before"] == row["after"]:
        note += f" kept the verdict {row['after']}."
    else:
        note += f" changed the verdict from {row['before']} to {row['after']}."
    if row["added"]:
        note += " Added " + ", ".join(row["added"]) + "."
    for item in row["withdrawn"]:
        note += f" {item['by']} withdrew {item['id']}."
    return note


def render_comparison(
    data: bytes, left: Journal, right: Journal, goal: str, *, left_target: str, right_target: str
) -> str:
    """Describe the checked observations without exposing evidence text."""
    report = verify_comparison(
        data, left, right, goal, left_target=left_target, right_target=right_target
    )
    lines = [f"Review of {goal}"]
    for key in ("left", "right"):
        desk = report[key]
        lines.append(f"{key.title()} desk {desk['receiver']} closes {desk['after']}.")
        if desk["gaps"]:
            steps = ", ".join(map(str, desk["gaps"]))
            lines.append(f"  Intermediate saves are unknown at steps {steps}.")
    previous = None
    for key in ("verdict", "evidence"):
        axis = report[key]
        result = "the same" if axis["result"] == "same" else axis["result"]
        lines.append(f"{key.title()} history is {result}.")
        if first := axis["first"]:
            if first == previous:
                lines.append("The same observed change marks both differences.")
                continue
            previous = first
            lines.append(f"First observed difference at change {first['index']}.")
            for side in ("left", "right"):
                lines.append(_describe(side.title(), first[side]))
    if group := report["publication"]:
        lines.append(f"Publication groups first differ at save position {group['at']}.")
    for name, label in (
        ("left_only", "Records only on the left"),
        ("right_only", "Records only on the right"),
        ("forks", "Incompatible records under shared IDs"),
    ):
        bucket = report["records"][name]
        if bucket["count"]:
            lines.append(f"{label} ({bucket['count']}). Inspect {bucket['first']} first.")
    return "\n".join(lines)
