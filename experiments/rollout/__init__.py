"""Measure which saved questions require a new review after a policy update."""

from statistics import median
from time import perf_counter_ns

from integrations.opa.adapter import GOALS
from premisewire import WireError
from premisewire.decision_table import prepare_table, verify_table
from premisewire.rollout import check_rollout, prepare_rollout

from ..contracts import Slot
from ..contracts.scenarios import statuses
from ..policy_exchange.scenarios import lookup
from .scenarios import NOTES, ORDINARY, VERSIONS
from .scenarios import scenarios as _scenarios

METHODS = ("app", "all", "full", "indexed")


def _questions(notes, before, after):
    result = []
    for note in notes:
        changes = [
            dict(goal=g, before=before[g], after=after[g])
            for g in note["goals"]
            if before[g] != after[g]
        ]
        result.append(dict(id=note["id"], action="reopen" if changes else "renew", changes=changes))
    return result


def _application(authority, load_feed, *, reopen_all):
    """Direct controls trust the job records. Neither creates a portable receipt."""
    host = authority()
    if host["grant"] != "both":
        return {"action": "deny"}
    feed = load_feed()
    if host != authority():
        return {"action": "deny"}
    notes = host["notes"]
    if reopen_all:
        return dict(action="checked", notes=[dict(id=n["id"], action="reopen") for n in notes])
    old = dict(feed, samples=feed["samples"][: host["prior_revision"]])

    def answers(approval, history):
        version = VERSIONS[approval["table"]["artifact"]]
        facts = lookup(history, approval["opening"])
        return dict(zip(GOALS, statuses(facts, version), strict=True))

    left = answers(host["before"], old)
    right = answers(host["after"], feed)
    return dict(action="checked", before=left, after=right, notes=_questions(notes, left, right))


def _exercise(trial, method, tables, plans):
    slot = Slot(trial.host)

    def feed():
        if trial.scenario == "partial":
            raise ValueError("partial grant opened a history")
        if trial.scenario == "withdraw" and not trial.at_use:
            slot.publish({"grant": "none"})
        return trial.feed

    def run():
        if method in ("app", "all"):
            return _application(slot.read, feed, reopen_all=method == "all")
        pin = trial.host["after"]["table"]["artifact"]
        plan = plans[pin] if method == "indexed" else None
        return check_rollout(slot.read, feed, tables.__getitem__, lambda: trial.stamp, plan=plan)

    report = run()
    if trial.scenario == "interrupt":
        # Stop after computing a complete result, before publishing even the first note.
        # Restart from the old receipt. No partial list or authority snapshot is resumed.
        retry = run()
        if retry != report or slot.used:
            raise ValueError("retry changed or duplicated a pending report")
        report = retry
    if trial.at_use:
        if report["action"] != "checked":
            raise ValueError("expected an approved result before the late withdrawal")
        slot.publish({"grant": "none"})
    if report["action"] == "checked":
        if not slot.use(trial.host, report["notes"]):
            if not trial.at_use:
                raise ValueError("reader ignored an observed withdrawal")
            report = {"action": "deny"}
    if len(slot.used) != int(report["action"] == "checked"):
        raise ValueError("expected one atomic publication per approved review")
    return report


def _rejected(trial, tables):
    try:
        verify_table(
            trial.stamp, lambda: trial.host["after"], lambda: trial.feed, tables.__getitem__
        )
    except WireError as error:
        if str(error) == "table delivery differs":
            return True
        raise
    raise ValueError("an obsolete receipt was accepted under the new policy")


def _expected(trial):
    row = dict(key=trial.key, scenario=trial.scenario)
    if trial.scenario in ("partial", "withdraw"):
        return dict(row, outcome="deny", notes=[], before={}, after={})
    return dict(
        row,
        outcome="checked",
        notes=_questions(NOTES, trial.before, trial.after),
        before=trial.before,
        after=trial.after,
    )


def _score(row, method, result, counts):
    if row["outcome"] == "deny":
        if result != {"action": "deny"}:
            raise ValueError("disclosure after denial")
        counts["withheld"] += len(NOTES)
        return
    if result["action"] != "checked":
        raise ValueError("unnecessary hold on an authorized review")
    if method == "app" and any(result[k] != row[k] for k in ("before", "after")):
        raise ValueError("application lookup differs from raw job labels")
    for expected, actual in zip(row["notes"], result["notes"], strict=True):
        required = expected["action"] == "reopen"
        reopened = actual["action"] == "reopen"
        counts["reopen" if reopened else "renew"] += 1
        counts["missed"] += int(required and not reopened)
        counts["unnecessary"] += int(not required and reopened)
        if method == "all":
            if actual != dict(id=expected["id"], action="reopen"):
                raise ValueError("expected a review request for every saved note")
            continue
        note = actual.copy()
        if method in ("full", "indexed") and not reopened:
            if len(bytes.fromhex(note.pop("receipt"))) != 32:
                raise ValueError("expected a complete replacement receipt")
        if expected != note:
            raise ValueError("saved note decision differs from the job labels")


def _pass(trials, rows, tables, pairs, rotation):
    start = perf_counter_ns()
    plans = {pin: prepare_rollout(tables[old], tables[pin]) for old, pin in pairs}
    setup = perf_counter_ns() - start
    totals = dict.fromkeys(METHODS, 0)
    counts = {key: dict(reopen=0, renew=0, withheld=0, missed=0, unnecessary=0) for key in METHODS}
    for index, (trial, row) in enumerate(zip(trials, rows, strict=True)):
        shift = (index + rotation) % len(METHODS)
        results = {}
        for key in METHODS[shift:] + METHODS[:shift]:
            start = perf_counter_ns()
            result = _exercise(trial, key, tables, plans)
            totals[key] += perf_counter_ns() - start
            _score(row, key, result, counts[key])
            results[key] = result
        if results["indexed"] != results["full"]:
            raise ValueError("using a change index altered the report or its receipts")
    return counts, setup, totals


def _policy_only(trials, tables):
    """Counterexample. Evaluate both revisions on today's jobs, losing the saved facts."""
    required = reopened = missed = unnecessary = notes = 0
    for trial in trials:
        if trial.scenario != "evidence":
            continue
        facts = lookup(trial.feed, trial.host["after"]["opening"])
        old, new = (
            tables[trial.host[side]["table"]["artifact"]].evaluate(facts)
            for side in ("before", "after")
        )
        if new != trial.after:
            raise ValueError("current policy differs from job labels")
        for note in trial.host["notes"]:
            needed = any(trial.before[g] != trial.after[g] for g in note["goals"])
            flagged = any(old[g] != new[g] for g in note["goals"])
            notes += 1
            required += needed
            reopened += flagged
            missed += needed and not flagged
            unnecessary += flagged and not needed
    return dict(
        notes=notes, required=required, reopen=reopened, missed=missed, unnecessary=unnecessary
    )


def study(*, details=False, measure=False):
    """Run all methods. Optional timings include retries and host publication."""
    trials = list(_scenarios())
    rows = [_expected(t) for t in trials]
    tables = {}
    pairs = []
    for trial in trials:
        before, after = (trial.host[k]["table"] for k in ("before", "after"))
        for binding in (before, after):
            pin = binding["artifact"]
            if pin not in tables:
                tables[pin] = prepare_table(trial.tables[pin], binding)
        pair = before["artifact"], after["artifact"]
        if pair not in pairs:
            pairs.append(pair)
    ordinary = [t for t in trials if t.scenario in ORDINARY]
    histories = {t.feed["digest"] for t in ordinary}
    if any({t.feed["digest"] for t in ordinary if t.scenario == s} != histories for s in ORDINARY):
        raise ValueError("expected paired policy and evidence updates")
    histories = len(histories)
    rejected = sum(_rejected(t, tables) for t in ordinary)
    retried = sum(t.scenario == "interrupt" for t in trials)
    if (histories, len(trials), rejected, retried, len(pairs)) != (72, 234, 216, 6, 2):
        raise ValueError("unexpected number of rollout scenarios")
    methods, _, _ = _pass(trials, rows, tables, pairs, 0)
    report = dict(
        histories=histories,
        trials=len(trials),
        notes=len(trials) * len(NOTES),
        methods=methods,
        policy_only=_policy_only(ordinary, tables),
        rejected=rejected,
        retried=retried,
    )
    if details:
        report["rows"] = rows
    if measure:
        # The correctness pass above warms all methods before timing three full sweeps.
        samples = [_pass(trials, rows, tables, pairs, n) for n in range(1, 4)]
        if any(counts != methods for counts, _, _ in samples):
            raise ValueError("timed sweep changed review decisions")
        report["timing"] = dict(
            repeats=len(samples),
            setup_ns=median(setup for _, setup, _ in samples),
            total_ns={key: median(ns[key] for _, _, ns in samples) for key in METHODS},
        )
    return report
