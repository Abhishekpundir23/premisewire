"""Check a compact account of the decisions visible at one receiving desk."""

from .engine import _atom
from .journal import Journal, _check_pin
from .model import WireError
from .protocol import _hash, canonical
from .watch import Watch

MAX_BRIEF = 1 << 20


def _citations(journal, inputs, ids):
    """Net change in relevant facts at the boundary, including inactive rule paths."""
    added = set()
    withdrawn = {}
    index = journal._log.by_id
    for key in ids:
        event = index[key]
        if event.kind == "assert":
            if _atom(event.value) in inputs:
                added.add(key)
        elif event.value in added:
            # The statement and its withdrawal arrived in the same group.
            added.remove(event.value)
        elif _atom(index[event.value].value) in inputs:
            withdrawn[event.value] = key
    return dict(
        added=sorted(added),
        withdrawn=[dict(id=key, by=withdrawn[key]) for key in sorted(withdrawn)],
    )


def _outcome(before, after, verdict, gaps, first):
    if before != after:
        return "changed"
    if verdict is not None:
        return "returned"
    if gaps:
        return "uncertain"
    return "evidence" if first is not None else "steady"


def _describe(journal, goal, since, target):
    if type(journal) is not Journal or type(since) is not str or type(target) is not str:
        raise WireError("expected a checked journal and two explicit pins")
    _check_pin(since)
    watch, report = Watch.replay(journal, [goal], since=since, target=target)
    answer = report["answers"][goal]
    before, after = answer["before"], answer["after"]
    first = first_verdict = last_verdict = None
    gaps = []
    steps = report["steps"]
    for at, step in enumerate(steps, 1):
        if step["kind"] == "gap":
            gaps.append(at)
        notice = step["changes"].get(goal)
        if notice is None:
            continue
        if first is None:
            first = at
        if notice["change"] == "verdict":
            if first_verdict is None:
                first_verdict = at
            last_verdict = at

    changes = []
    status = before
    selected = {first, first_verdict, last_verdict}
    for at, step in enumerate(steps, 1):
        notice = step["changes"].get(goal)
        if notice is None:
            continue
        # Even omitted steps can affect the status just before the final change.
        if at in selected:
            changes.append(
                dict(
                    at=at,
                    kind=step["kind"],
                    change=notice["change"],
                    before=status,
                    after=notice["status"],
                    **_citations(journal, watch._plan.inputs[goal], step["events"]),
                )
            )
        status = notice["status"]
    return dict(
        format="premisewire/journal-brief/1",
        receiver=journal.receiver,
        goal=goal,
        since=since,
        target=target,
        before=before,
        after=after,
        receipt=_hash(watch.receipt(goal)),
        steps=len(steps),
        gaps=gaps,
        first=first,
        first_verdict=first_verdict,
        last_verdict=last_verdict,
        outcome=_outcome(before, after, first_verdict, gaps, first),
        findings=answer["findings"],
        changes=changes,
    )


def decision_brief(journal: Journal, goal: str, *, since: str, target: str) -> bytes:
    """Describe a trusted interval as canonical JSON, without copying evidence text."""
    data = canonical(_describe(journal, goal, since, target)).encode()
    if len(data) > MAX_BRIEF:
        raise WireError("journal brief exceeds 1 MiB")
    return data


def verify_brief(data: bytes, journal: Journal, goal: str, *, since: str, target: str) -> dict:
    """Recompute from the host's journal and pins. Never select context from the message."""
    if type(data) is not bytes or len(data) > MAX_BRIEF:
        raise WireError("expected a journal brief of at most 1 MiB")
    result = _describe(journal, goal, since, target)
    if canonical(result).encode() != data:
        raise WireError("journal brief differs from verified history")
    return result


def render_brief(data: bytes, journal: Journal, goal: str, *, since: str, target: str) -> str:
    """Render only a verified local account. The target is historical, not a live approval."""
    report = verify_brief(data, journal, goal, since=since, target=target)
    messages = {
        "steady": "No change in verdict or active evidence was recorded.",
        "evidence": "Active evidence changed while the verdict stayed the same.",
        "changed": "The closing verdict differs from the opening verdict.",
        "returned": "The verdict changed and returned to its opening value.",
        "uncertain": "The endpoints agree. A gap prevents confirming an uninterrupted verdict.",
    }
    lines = [
        f"{goal} at {report['receiver']}",
        f"Opening verdict {report['before']}. Closing verdict {report['after']}.",
        messages[report["outcome"]],
    ]
    if report["gaps"]:
        positions = ", ".join(map(str, report["gaps"]))
        lines.append(f"Intermediate saves are unknown for steps {positions}.")
    for row in report["changes"]:
        at = row["at"]
        label = "Gap endpoint" if row["kind"] == "gap" else "Save"
        if row["change"] == "verdict":
            note = f"the verdict moved from {row['before']} to {row['after']}"
        else:
            note = f"the evidence changed and the verdict remained {row['after']}"
        lines.append(f"{label} {at} shows {note}.")
        if row["added"]:
            lines.append("  Added " + ", ".join(row["added"]))
        for withdrawal in row["withdrawn"]:
            lines.append(f"  {withdrawal['by']} withdrew {withdrawal['id']}")
    lines.append(f"Checked through {target}")
    return "\n".join(lines)
