"""Measure verified receipt and history reads against a dedicated release application."""

from collections import defaultdict
from functools import partial
from hashlib import sha256
from itertools import pairwise
from statistics import median
from time import perf_counter_ns

from premisewire import Watch, canonical, policy_id, receipt

from ..journal.schedules import require
from ..visibility.reference import _change, findings
from .releases import releases

METHODS = ("application", "verified_app", "replay", "cold", "warm")


def _apply(active, events):
    for event in events:
        if event.kind == "retract":
            del active[event.value]
        else:
            key = canonical([event.id, event.value, event.evidence]).encode()
            active[event.id] = (event.value, sha256(key).hexdigest())


def _decisions(active, goals):
    """Direct app for these positive-input fixtures, with one active report per input."""
    facts = {atom: (key, proof) for key, (atom, proof) in active.items()}
    require(len(facts) == len(active), "release app requires unique active inputs")
    result = {}
    for goal in goals:
        test = "passed" + goal.removeprefix("ship")
        yes = "approved" in facts and test in facts
        no = "blocked" in facts
        status = ("unknown", "refuted", "supported", "conflict")[2 * yes + no]
        inputs = ("approved", test, "blocked")
        result[goal] = dict(status=status, facts=dict(facts[a] for a in inputs if a in facts))
    return result


def _application(pid, active, prior, groups):
    current = active.copy()
    states = [prior]
    for events in groups:
        _apply(current, events)
        states.append(_decisions(current, prior))
    receipts = {}
    answers = {}
    changes = [{} for _ in states[1:]]
    for goal in prior:
        rows = [state[goal] for state in states]
        for step, (a, b) in zip(changes, pairwise(rows), strict=True):
            kind = _change(a, b)
            if kind != "none":
                step[goal] = dict(status=b["status"], change=kind)
        answers[goal] = dict(
            before=rows[0]["status"],
            after=rows[-1]["status"],
            evidence_changed=rows[0]["facts"] != rows[-1]["facts"],
            findings=findings(rows),
        )
        receipts[goal] = dict(format="premisewire/receipt/1", policy=pid, goal=goal, **rows[-1])
    return receipts, answers, changes


def _verified(app, start, data, target, offset, skip):
    received = start.apply(data, target=target)
    events = received.events
    groups = []
    for row in received.boundaries[skip:]:
        require(row["kind"] == "commit", "this app expects complete history")
        stop = offset + len(row["events"])
        groups.append(events[offset:stop])
        offset = stop
    require(offset == len(events), "unread events")
    return app(groups)


def _full(policy, goals, start, data, target):
    end = start.apply(data, target=target)
    events = end.events
    return (
        {g: receipt(policy, events, g) for g in goals},
        {g: end.visibility(g, since=start.pin) for g in goals},
    )


def _watch(start, goals, data, target, warm=None):
    current = warm if warm is not None else Watch(start, goals)
    # Keep the original per-publication baseline when the default strategy evolves.
    saved, report = current.advance(data, target=target, strategy="incremental")
    return {g: saved.receipt(g) for g in goals}, report


def _plan(ref, groups):
    start, end = ref.journals(groups, 1)
    data = end.update(start.pin)
    report = ref.expected(start, end, None)
    active = {}
    _apply(active, start.events)
    app = partial(_application, policy_id(ref.policy), active, _decisions(active, ref.goals))
    common = (start, data, end.pin)
    methods = dict(
        application=partial(app, groups[1:]),
        verified_app=partial(_verified, app, *common, len(start.events), len(start.boundaries)),
        replay=partial(_full, ref.policy, ref.goals, *common),
        cold=partial(_watch, start, ref.goals, data, end.pin),
        warm=partial(_watch, start, ref.goals, data, end.pin, Watch(start, ref.goals)),
    )
    return methods, ref.receipts[len(ref.events)], report


def _check(name, result, receipts, report):
    require(result[0] == receipts, "timed receipt differs")
    answers = report["answers"]
    changes = [s["changes"] for s in report["steps"]]
    if name == "replay":
        require(result[1].keys() == answers.keys(), "timed replay omitted a goal")
        for g, answer in answers.items():
            actual = result[1][g]
            require(all(actual[k] == v for k, v in answer.items()), "timed replay differs")
            status = answer["before"]
            for step, expected in zip(actual["steps"], changes, strict=True):
                require(step["change"] == expected.get(g, {}).get("change", "none"), "wrong change")
                status = expected.get(g, {}).get("status", status)
                require(step["status"] == status, "wrong verdict")
    elif name in ("cold", "warm"):
        require(result[1] == report, "timed watch differs")
    else:
        require(result[1:] == (answers, changes), "timed app differs")


def _sweep(plan, rounds):
    methods, receipts, report = plan
    elapsed = defaultdict(list)
    # Discard a warmup and rotate the starting method through all positions.
    for i in range(rounds + 1):
        offset = i % len(METHODS)
        for name in METHODS[offset:] + METHODS[:offset]:
            call = methods[name]
            start = perf_counter_ns()
            result = call()
            stop = perf_counter_ns()
            _check(name, result, receipts, report)
            del result
            if i:
                elapsed[name].append(stop - start)
    return dict(samples_ns=elapsed, median_ns={k: median(v) for k, v in elapsed.items()})


def measure():
    return {
        name: _sweep(_plan(ref, groups), 5 if name == "long" else 25)
        for name, ref, groups in releases()
    }


if __name__ == "__main__":
    print(canonical(measure()))
