"""Exchange checked reports between indexed Python and independent Node.js readers."""

import argparse
import subprocess
from pathlib import Path

from integrations.opa.adapter import GOALS, LocalOPA
from premisewire import WireError, canonical
from premisewire.decision_table import compile_table, prepare_table
from premisewire.protocol import decode
from premisewire.rollout import check_rollout, prepare_rollout, verify_rollout

from ..contracts.scenarios import PINS, files
from .scenarios import ORDINARY, scenarios


def _approved(trials, opa):
    store = trials[0].tables
    bindings = {t.host["after"]["table"]["artifact"]: t.host["after"]["table"] for t in trials}
    first = trials[0].host["before"]["table"]
    bindings[first["artifact"]] = first
    if opa is not None:
        sources = files()
        sources[
            next(t.host["after"]["table"]["rego"] for t in trials if t.scenario == "source")
        ] = sources[PINS["v1"]["rego"]] + b"\n"
        evaluate = LocalOPA(opa)
        for pin, binding in bindings.items():
            rego = binding["rego"]
            raw = compile_table(sources[rego], rego_pin=rego, goals=list(GOALS), evaluate=evaluate)
            if raw != store[pin]:
                raise ValueError("OPA did not reproduce the approved table")
    prepared = {pin: prepare_table(raw, bindings[pin]) for pin, raw in store.items()}
    plans = {
        pin: prepare_rollout(prepared[first["artifact"]], table)
        for pin, table in prepared.items()
        if pin != first["artifact"]
    }
    return prepared, plans


def _inputs(trial, prepared):
    return lambda: trial.feed, prepared.__getitem__, lambda: trial.stamp


def _verify(trial, reply, prepared, plan):
    if reply["stale"] != "reject" or reply["withdrawn"] != "deny":
        raise ValueError("peer accepted an expired report")
    host = trial.host
    inputs = _inputs(trial, prepared)
    report = reply["reply"]
    result = verify_rollout(report, lambda: host, *inputs, plan=plan)
    updated = dict(host, after=dict(host["after"], epoch=host["after"]["epoch"] + 1))
    calls = iter([host] * 5 + [{"grant": "none"}])
    if verify_rollout(report, lambda: next(calls), *inputs, plan=plan) != {"action": "deny"}:
        raise ValueError("withdrawal ignored")
    try:
        verify_rollout(report, lambda: updated, *inputs, plan=plan)
    except WireError as error:
        if str(error) != "rollout delivery differs":
            raise
        return result
    raise ValueError("accepted a report issued for the previous permission epoch")


def exchange(opa=None):
    trials = [t for t in scenarios() if t.scenario in ORDINARY]
    prepared, plans = _approved(trials, opa)
    offers = []
    for trial in trials:
        plan = plans[trial.host["after"]["table"]["artifact"]]
        report = check_rollout(lambda t=trial: t.host, *_inputs(trial, prepared), plan=plan)
        offers.append(
            dict(host=trial.host, feed=trial.feed, stamp=trial.stamp.hex(), report=report)
        )
    payload = dict(
        offers=offers, files={pin: raw.decode("ascii") for pin, raw in trials[0].tables.items()}
    )
    replies = decode(
        subprocess.run(
            ["node", str(Path(__file__).with_name("peer.mjs"))],
            input=canonical(payload).encode(),
            stdout=subprocess.PIPE,
            check=True,
            timeout=90,
        ).stdout
    )
    reopened = renewed = 0
    for trial, reply in zip(trials, replies, strict=True):
        plan = plans[trial.host["after"]["table"]["artifact"]]
        result = _verify(trial, reply, prepared, plan)
        for note, subscription in zip(result["notes"], trial.host["notes"], strict=True):
            expected = [
                dict(goal=g, before=trial.before[g], after=trial.after[g])
                for g in subscription["goals"]
                if trial.before[g] != trial.after[g]
            ]
            if note["changes"] != expected or note["id"] != subscription["id"]:
                raise ValueError("note differs from trusted job labels")
            reopened += note["action"] == "reopen"
            renewed += note["action"] == "renew"
    if (len(trials), reopened, renewed) != (216, 309, 555):
        raise ValueError("unexpected rollout results")
    return dict(
        engine="fixture" if opa is None else "opa",
        reports_per_direction=len(trials),
        reopened_per_direction=reopened,
        renewed_per_direction=renewed,
        obsolete_rejected_per_direction=len(trials),
        withdrawn_per_direction=len(trials),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opa", type=Path, help="rebuild all three tables with trusted OPA")
    print(canonical(exchange(parser.parse_args().opa)))
