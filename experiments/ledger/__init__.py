"""Compare review queues across repeated changes to the same synthetic builds."""

import sqlite3
from collections import Counter
from contextlib import closing
from itertools import pairwise
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

from premisewire import WireError, canonical
from premisewire.ledger import ReviewLedger

from ..policy_exchange.scenarios import lookup
from .scenarios import NOTES, VERSIONS, answers, histories

METHODS = ("adjacent", "baseline", "replay", "ledger")


def _reference(steps, start, end, note):
    """Reconstruct transitions directly from the raw job labels, including reversals."""
    epochs = range(start, end + 1)
    changes = []
    changed = set()
    for goal in note["goals"]:
        series = [steps[i - 1].answers[goal] for i in epochs]
        observed = []
        for i, (left, right) in enumerate(pairwise(series), start + 1):
            if left != right:
                changed.add(i)
                if right not in observed:
                    observed.append(right)
        if observed:
            changes.append(
                dict(goal=goal, baseline=series[0], current=series[-1], observed=observed)
            )
    if changed:
        return dict(
            id=note["id"],
            first_epoch=min(changed),
            last_epoch=max(changed),
            updates=len(changed),
            changes=changes,
        )


def _plan(history):
    """Score each snapshot before the scripted human acknowledgment at epoch three."""
    if tuple(step.version for step in history.steps) != VERSIONS:
        raise ValueError("missing or reordered policy epoch")
    last = dict.fromkeys((note["id"] for note in NOTES), 1)
    expected = []
    for epoch, step in enumerate(history.steps, 1):
        facts = lookup(step.feed, step.host["approval"]["opening"])
        if answers(facts, step.version) != step.answers:
            raise ValueError("trusted job lookup differs from raw export labels")
        pending = [
            row
            for note in NOTES
            if (row := _reference(history.steps, last[note["id"]], epoch, note))
        ]
        expected.append(pending)
        if epoch == 3 and any(p["id"] == "citation" for p in pending):
            last["citation"] = epoch
    return expected, last["citation"] == 3


def _direct(history, method, acknowledge):
    """In-memory controls trust the current job log and a catalog of immutable policies."""
    state = {}
    queue = []
    for epoch, step in enumerate(history.steps, 1):
        current = dict(epoch=epoch, revision=len(step.feed["samples"]), version=step.version)
        cache = {}

        def read(ref, step=step, cache=cache):
            key = ref["epoch"]
            if key not in cache:
                feed = dict(step.feed, samples=step.feed["samples"][: ref["revision"]])
                facts = lookup(feed, step.host["approval"]["opening"])
                cache[key] = answers(facts, ref["version"])
            return cache[key]

        latest = read(current)
        pending = []
        for note in NOTES:
            name = note["id"]
            if method == "adjacent":
                refs = [state or current]
            elif method == "baseline":
                refs = [state.setdefault(name, current)]
            else:
                start = state.setdefault("ack", {}).get(name, 1)
                refs = state.setdefault("history", [])[start - 1 :]
            if any(read(ref)[goal] != latest[goal] for ref in refs for goal in note["goals"]):
                pending.append(name)
        queue.append(pending)
        if method == "adjacent":
            state = current
        elif method == "replay":
            state["history"].append(current)
        if acknowledge and epoch == 3:
            if method == "baseline":
                state["citation"] = current
            elif method == "replay":
                state["ack"]["citation"] = epoch
    return queue, state


def _retry(result, previous, events, event):
    if result != dict(previous, action=result["action"]):
        raise ValueError("retry changed a review")
    events.append(dict(event=event, outcome=result["action"]))


def _withdraw(ledger, step, events):
    """Withdraw authorization during the feed read, then restore before the real update."""
    host = step.host

    def load():
        nonlocal host
        host = {"grant": "none"}
        return step.feed

    result = ledger.advance(lambda: host, load, *step.args()[2:])
    if result != {"action": "deny"}:
        raise ValueError("withdrawal exposed a pending review")
    events.append(dict(event="withdraw", outcome=result["action"]))


def _ledger(path, history, acknowledge, probe):
    ledger = ReviewLedger(path)
    reports, events = [], []
    ticket = None
    for epoch, step in enumerate(history.steps, 1):
        controls = []
        events.append(controls)
        if probe and epoch == 5:
            _withdraw(ledger, step, controls)
        apply = ledger.enroll if epoch == 1 else ledger.advance
        result = apply(*step.args())
        reports.append(result)
        if probe and epoch == 4:
            _retry(apply(*step.args()), result, controls, "retry_update")
        if not acknowledge or not (epoch == 3 or probe and epoch == 2):
            continue
        if probe and epoch == 3:
            try:
                ledger.acknowledge("citation", ticket, *step.args())
            except WireError as error:
                if str(error) != "stale or mismatched review acknowledgment":
                    raise
                controls.append(dict(event="late_ack", outcome="rejected"))
            else:
                raise ValueError("an expired ticket acknowledged a later review")
        ticket = next(row["ticket"] for row in result["pending"] if row["id"] == "citation")
        if epoch == 3:
            updated = ledger.acknowledge("citation", ticket, *step.args())
            kept = [row for row in result["pending"] if row["id"] != "citation"]
            if updated != dict(result, action="acknowledged", pending=kept):
                raise ValueError("acknowledgment must remove exactly the selected note")
            if probe:
                retry = ledger.acknowledge("citation", ticket, *step.args())
                _retry(retry, updated, controls, "retry_ack")
    return reports, events


def _check(reports, expected):
    queue = []
    for epoch, (report, truth) in enumerate(zip(reports, expected, strict=True), 1):
        action = "enrolled" if epoch == 1 else "advanced"
        if report["action"] != action or report["epoch"] != epoch:
            raise ValueError("review applied out of order")
        actual = [dict(item) for item in report["pending"]]
        for note in actual:
            if len(bytes.fromhex(note.pop("ticket"))) != 32:
                raise ValueError("incomplete review ticket")
        if actual != truth:
            raise ValueError("durable review differs from raw job transitions")
        queue.append([note["id"] for note in actual])
    return queue


def _bytes(path):
    # Include keys and checksum. SQLite pages, indexes and journals are separate.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        (row,) = db.execute("SELECT reviewer,case_id,body,checksum FROM review_ledgers")
    return sum(len(value.encode()) for value in row)


def _score(queue, required, counts):
    omitted = set()
    for ids, truth in zip(queue, required, strict=True):
        selected, expected = set(ids), set(truth)
        if len(selected) != len(ids):
            raise ValueError("duplicate note in a review")
        counts["pending"] += len(ids)
        counts["missed"] += len(expected - selected)
        counts["unnecessary"] += len(selected - expected)
        omitted.update(expected - selected)
    counts["distinct_missed"] += len(omitted)


def _pass(plans, rotation, details=False):
    wall, cpu, files = Counter(), Counter(), 0
    counts = {
        m: dict(pending=0, missed=0, distinct_missed=0, unnecessary=0, retained_bytes=0)
        for m in METHODS
    }
    rows, controls = [], []
    with TemporaryDirectory() as directory:
        for index, (history, expected, acknowledge) in enumerate(plans):
            # The steady/recovered pair shares a case ID but represents two alternative worlds.
            path = Path(directory).absolute() / f"{index}.sqlite"
            required = [[p["id"] for p in items] for items in expected]
            queues = {}
            shift = (index + rotation) % len(METHODS)
            for method in METHODS[shift:] + METHODS[:shift]:
                start, tick = perf_counter_ns(), process_time_ns()
                if method == "ledger":
                    reports, events = _ledger(path, history, acknowledge, probe=not rotation)
                else:
                    queue, state = _direct(history, method, acknowledge)
                cpu[method] += process_time_ns() - tick
                wall[method] += perf_counter_ns() - start
                if method == "ledger":
                    queue = _check(reports, expected)
                    retained = _bytes(path)
                    files += path.stat().st_size
                    controls.extend(item for items in events for item in items)
                else:
                    retained = len(canonical(state).encode())
                    if method == "replay" and queue != required:
                        raise ValueError("full replay lost a pending review")
                counts[method]["retained_bytes"] += retained
                _score(queue, required, counts[method])
                queues[method] = queue
            if details:
                steps = [
                    dict(
                        epoch=i + 1,
                        version=step.version,
                        revision=len(step.feed["samples"]),
                        answers=step.answers,
                        pending=queues["ledger"][i],
                        expected=required[i],
                        baseline=queues["baseline"][i],
                        adjacent=queues["adjacent"][i],
                        replay=queues["replay"][i],
                        controls=events[i],
                        acknowledged=["citation"] if acknowledge and i == 2 else [],
                    )
                    for i, step in enumerate(history.steps)
                ]
                rows.append(dict(key=history.key, steps=steps))
    return counts, controls, rows, dict(cpu_ns=cpu, wall_ns=wall), files


def study(*, details=False, measure=False):
    """Score four updates per history. Time normal processing separately from fault probes."""
    plans = [(h, *_plan(h)) for h in histories()]
    keys = {h.key for h, _, _ in plans}
    feeds = {h.steps[-1].feed["digest"] for h, _, _ in plans}
    if (len(plans), len(keys), len(feeds)) != (72, 72, 72):
        raise ValueError("expected 72 distinct paired histories")
    methods, events, rows, _, files = _pass(plans, 0, details)
    controls = Counter(item["event"] for item in events)
    duplicates = sum(
        item["outcome"] != "duplicate" for item in events if item["event"].startswith("retry_")
    )
    if duplicates:
        raise ValueError("a retry was not recognized as a duplicate")
    required = sum(len(items) for _, expected, _ in plans for items in expected)
    acknowledgments = sum(ack for _, _, ack in plans)
    if controls != dict(
        late_ack=acknowledgments,
        retry_ack=acknowledgments,
        retry_update=len(plans),
        withdraw=len(plans),
    ):
        raise ValueError("missing interruption control")
    report = dict(
        histories=len(plans),
        notes=len(plans) * len(NOTES) * (len(VERSIONS) - 1),
        required=required,
        acknowledged=acknowledgments,
        controls=dict(controls),
        duplicate_applications=duplicates,
        methods=methods,
    )
    if details:
        report["rows"] = rows
    if measure:
        samples = [_pass(plans, rotation) for rotation in range(1, 4)]
        if any(counts != methods for counts, *_ in samples):
            raise ValueError("timed sweep changed review decisions or retained state")
        report["sqlite_bytes"] = files
        report["timing"] = dict(repeats=len(samples))
        for clock in ("cpu_ns", "wall_ns"):
            report["timing"][clock] = {
                m: median(times[clock][m] for _, _, _, times, _ in samples) for m in METHODS
            }
    return report
