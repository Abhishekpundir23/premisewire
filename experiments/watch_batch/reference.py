"""Closed-form costs for the route fixtures, with full visibility and receipt answer keys."""

from dataclasses import dataclass

from premisewire import Journal, receipt

from ..journal.schedules import require
from .routes import Delivery, Schedule


@dataclass(frozen=True)
class Expected:
    plan: dict
    report: dict
    receipts: dict


def _cleared(values, lane):
    return {"permit", f"clear{lane}", "!unsafe"} <= values and not values & {
        "!permit",
        f"!clear{lane}",
        "unsafe",
    }


def _costs(spec, goals, start, end, steps):
    """Count reachable and changed premises from active reports, without the watch graph."""
    live = {}
    for event in start.events:
        if event.kind == "assert":
            live[event.id] = event.value
        else:
            del live[event.value]
    events = {e.id: e for e in end.events}
    lanes = {f"clear{i}" for i in range(spec.routes)}
    relevant = lanes | {"permit", "unsafe", "blocked"}
    width = spec.rules_per_route
    potential = checks = hashed = 0
    for step in steps:
        before = set(live.values())
        touched = set()
        for key in step["events"]:
            event = events[key]
            if event.kind == "assert":
                live[key] = event.value
                atom = event.value.removeprefix("!")
                hashed += atom in relevant
            else:
                atom = live.pop(event.value).removeprefix("!")
            touched.add(atom)
        after = set(live.values())
        changed = {s.removeprefix("!") for s in before ^ after}
        for i, goal in enumerate(goals):
            gate = {"permit", "clear" + str(i), "unsafe"}
            if touched & gate:
                potential += width
            elif "blocked" in touched:
                potential += 2

            # The first gate is active only with all three uncontested signs.
            # The intermediate relays copy this Boolean. A blocker can also
            # activate the opposite final rule without visiting any relay.
            gate_input = bool(changed & gate)
            blocker = "blocked" in changed
            now = _cleared(after, i)
            flipped = _cleared(before, i) != now
            if width == 2:
                checks += 2 * (gate_input or blocker)
            else:
                checks += gate_input + (width - 3) * flipped + 2 * (flipped or blocker)
            verdict = ("unknown", "refuted", "supported", "conflict")[
                2 * now + ("blocked" in after)
            ]
            require(step["statuses"][goal] == verdict, "route decision differs from full replay")
    rules = spec.routes * width
    n = len(steps)
    batch = n >= 8 and potential >= 8 * n and potential >= 4 * rules
    require(checks <= potential <= n * rules, "invalid work bound")
    plan = dict(
        publications=n,
        rules=rules,
        potential=potential,
        strategy="batch" if batch else "incremental",
    )
    return plan, dict(rules=checks, hashed=hashed)


def expected(spec: Schedule, case: Delivery, start: Journal, end: Journal) -> Expected:
    groups = end.boundaries[len(start.boundaries) :]
    steps = [dict(**group, changes={}, statuses={}) for group in groups]
    answers = {}
    receipts = {}
    for goal in case.goals:
        full = end.visibility(goal, since=start.pin)
        receipts[goal] = receipt(case.policy, end.events, goal)
        require(receipts[goal]["status"] == full["after"], "receipt differs from full replay")
        answers[goal] = {k: full[k] for k in ("before", "after", "evidence_changed", "findings")}
        for step, row in zip(steps, full["steps"], strict=True):
            require(
                step["kind"] == row["kind"] and step["events"] == row["events"], "wrong boundary"
            )
            step["statuses"][goal] = row["status"]
            if row["change"] != "none":
                step["changes"][goal] = dict(change=row["change"], status=row["status"])
    plan, work = _costs(spec, case.goals, start, end, steps)
    for step in steps:
        del step["statuses"]
    report = dict(
        format="premisewire/watch/1",
        since=start.pin,
        target=end.pin,
        events=len(end.events) - len(start.events),
        complete=all(s["kind"] == "commit" for s in steps),
        steps=steps,
        answers=answers,
        work=work,
    )
    return Expected(plan, report, receipts)
