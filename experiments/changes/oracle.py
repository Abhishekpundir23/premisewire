"""Brute force on at most six messages. No change queries are used here."""

from itertools import combinations, pairwise, permutations

from premisewire import canonical, receipt

from ..transfer.checkers import conventional


def _ordered(events):
    previous = {}
    for event in events:
        if previous.get(event.agent, 0) >= event.seq:
            return False
        previous[event.agent] = event.seq
    return True


def windows(events):
    """Once per distinct opening snapshot, independently enumerate the remaining orders."""
    if not 1 <= len(events) <= 6:
        raise ValueError("exhaustive fixture requires 1–6 events")
    by_writer = sorted(events, key=lambda e: (e.agent, e.seq))
    for n in range(len(events)):
        for start in combinations(by_writer, n):
            suffix = tuple(e for e in by_writer if e not in start)
            if _ordered(start + suffix):
                # permutations emits the first differing writer in ascending order.
                yield start, [path for path in permutations(suffix) if _ordered(path)]


def _check_receipt(policy, events, goal, relevant):
    result = receipt(policy, events, goal)
    # Build a dictionary check from the event stream itself. Numbering of
    # the original reports may have included unclear readings.
    rows, labels, active = [], [], {}
    for event in events:
        if event.kind == "assert":
            atom = event.value.removeprefix("!")
            label = "no" if event.value.startswith("!") else "yes"
            active[event.id] = atom
            ref = None
        else:
            atom = active.pop(event.value)
            ref, label = event.value, "withdraw"
        rows.append(dict(id=event.id, atom=atom, ref=ref))
        labels.append(label)
    wanted = {key for key, atom in active.items() if atom in relevant}
    if (
        result["status"] != conventional(policy, rows, labels, goal)
        or result["facts"].keys() != wanted
    ):
        raise ValueError("receipt differs from independent replay")
    return result


def _classify(receipts):
    states = [r["status"] for r in receipts]
    # A return needs two equal values separated by at least one different value.
    returned = any(
        states[a] == states[c] != states[b] for a, b, c in combinations(range(len(states)), 3)
    )
    return dict(
        changed=len(set(states)) > 1,
        returned=returned,
        conflict="conflict" in states,
        evidence_only=any(
            a["status"] == b["status"] and a["facts"] != b["facts"] for a, b in pairwise(receipts)
        ),
    )


def _change(a, b):
    if a["status"] != b["status"]:
        return "verdict"
    return "evidence" if a["facts"] != b["facts"] else "none"


def size(value):
    return len(canonical(value).encode())


def replay(policy, goal, start, path):
    relevant = {goal}
    while True:
        old = relevant.copy()
        for rule in policy.rules:
            if rule.head.removeprefix("!") in relevant:
                relevant.update(atom.removeprefix("!") for atom in rule.body)
        if old == relevant:
            break
    chain = start + path
    records = [
        _check_receipt(policy, chain[:n], goal, relevant) for n in range(len(start), len(chain) + 1)
    ]
    endpoints = [records[0], records[-1]]
    steps = [
        dict(event=event.id, status=b["status"], change=_change(a, b))
        for event, (a, b) in zip(path, pairwise(records), strict=True)
    ]
    return dict(
        before=records[0]["status"],
        after=records[-1]["status"],
        evidence_changed=records[0]["facts"] != records[-1]["facts"],
        order=[e.id for e in path],
        steps=steps,
        actual=_classify(records),
        endpoint=_classify(endpoints),
        endpoint_bytes=size(endpoints),
        receipt_bytes=size(records),
    )


def findings(paths):
    results = {}
    for key in paths[0]["actual"]:
        yes = [item["order"] for item in paths if item["actual"][key]]
        no = [item["order"] for item in paths if not item["actual"][key]]
        results[key] = dict(
            result="sometimes" if yes and no else "always" if yes else "never",
            count=str(len(yes)),
            yes=yes[0] if yes else None,
            no=no[0] if no else None,
        )
    return results
