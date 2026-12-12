"""Independent reference for small cases. Replay each legal report sequence as events."""

from premisewire import evaluate, make_event


def choice(label):
    # Inside the oracle a withdrawal is named by its target.
    if label and ":" in label:
        return {"reading": "withdraw", "ref": label}
    return {"reading": label, "ref": None}


def completions(policy, events, goal, rows):
    """Enumerate every valid reading, tracking real event IDs after skipped reports."""
    rows = tuple(rows)  # (report ID, unsigned atom, evidence text)
    retired = {e.value for e in events if e.kind == "retract"}
    live = {"event:" + e.id: e for e in events if e.kind == "assert" and e.id not in retired}

    def walk(history, active, path):
        if len(path) == len(rows):
            yield path, evaluate(policy, history, goal)["status"]
            return
        name, atom, text = rows[len(path)]
        writer = name.partition(":")[0]
        yield from walk(history, active, (*path, "unclear"))
        for label, literal in (("yes", atom), ("no", "!" + atom)):
            event = make_event(policy, history, writer, "assert", literal, text)
            updated = active | {"report:" + name: event}
            yield from walk((*history, event), updated, (*path, label))
        for target, claim in active.items():
            if claim.agent == writer and claim.value.removeprefix("!") == atom:
                event = make_event(policy, history, writer, "retract", claim.id, text)
                updated = active.copy()
                del updated[target]
                yield from walk((*history, event), updated, (*path, target))

    return dict(walk(events, live, ()))
