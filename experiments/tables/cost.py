"""Local setup and decision costs on the same 72 authorized histories per policy.

Use a trusted OPA executable. Each real Rego evaluation includes a fresh local
process. Cold and prepared decisions both start from in-memory policy storage.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from integrations.opa.adapter import GOALS, LocalOPA
from premisewire import canonical
from premisewire.decision_table import compile_table, decide_table, prepare_table
from premisewire.review_contract import decide_contract

from ..contracts.scenarios import PINS, files, plans, statuses
from ..policy_exchange.scenarios import lookup
from . import binding as approved_binding

_HISTORIES = 72
_REPEATS = 3
_SETUP_REPEATS = 3
_METHODS = ("direct", "wire", "opa", "cold", "prepared")
# Exact source, paired Wire and emitted table sizes for the two pinned revisions.
_SIZES = {"v1": (596, 477, 429), "v2": (637, 550, 429)}


def _break_even(cost, ns):
    """First whole read count at which setup plus median reads costs at most OPA."""
    result = {}
    for key in ("cold", "prepared"):
        saving = ns["opa"] - ns[key]
        setup = cost["compile_ns"] + (cost["prepare_ns"] if key == "prepared" else 0)
        result[key] = (setup + saving - 1) // saving if saving > 0 else None
    return result


def _positive(value):
    return type(value) is int and 0 < value < 2**53


def validate(report):
    """Require both revisions, exact payload sizes and consistent break-even counts."""
    if (
        type(report) is not dict
        or report.keys() != {"engine", "histories", "repeats", "setup_repeats", "rows"}
        or report["engine"] != "opa"
        or not all(_positive(report[k]) for k in ("histories", "repeats", "setup_repeats"))
        or report["histories"] != _HISTORIES
        or report["repeats"] != _REPEATS
        or report["setup_repeats"] != _SETUP_REPEATS
        or type(report["rows"]) is not list
        or len(report["rows"]) != len(_SIZES)
    ):
        raise ValueError("expected the complete local OPA benchmark")
    sizes = ("source_bytes", "wire_bytes", "table_bytes")
    for row, (version, expected) in zip(report["rows"], _SIZES.items(), strict=True):
        if (
            type(row) is not dict
            or row.keys()
            != {"version", *sizes, "compile_ns", "prepare_ns", "median_ns", "break_even"}
            or row["version"] != version
            or not all(_positive(row[k]) for k in (*sizes, "compile_ns", "prepare_ns"))
            or tuple(row[k] for k in sizes) != expected
        ):
            raise ValueError("expected the pinned table revision and setup measurements")
        ns = row["median_ns"]
        counts = row["break_even"]
        if (
            type(ns) is not dict
            or ns.keys() != set(_METHODS)
            or not all(_positive(v) for v in ns.values())
            or type(counts) is not dict
            or not all(v is None or _positive(v) for v in counts.values())
            or counts != _break_even(row, ns)
        ):
            raise ValueError("invalid decision times or break-even counts")


def _setup(version, store, evaluate):
    approved = approved_binding(version)
    pins = PINS[version]
    source = store[pins["rego"]]
    compile_times, prepare_times = [], []
    for _ in range(_SETUP_REPEATS):
        start = perf_counter_ns()
        raw = compile_table(source, rego_pin=pins["rego"], goals=list(GOALS), evaluate=evaluate)
        digest = sha256(raw).hexdigest()
        compile_times.append(perf_counter_ns() - start)
        if digest != approved["artifact"]:
            raise ValueError("compiled table differs from the approved example")
        start = perf_counter_ns()
        prepared = prepare_table(raw, approved)
        prepare_times.append(perf_counter_ns() - start)
    row = dict(
        version=version,
        source_bytes=len(source),
        wire_bytes=len(store[pins["wire"]]),
        table_bytes=len(raw),
        compile_ns=int(median(compile_times)),
        prepare_ns=int(median(prepare_times)),
    )
    return row, approved, raw, prepared


def _direct(trial):
    # A trusted application reads jobs once and implements both versions in
    # code. It checks no feed or policy digests and invokes no policy engine.
    host = trial.live
    if host["grant"] != "both":
        return {"action": "deny"}
    facts = lookup(trial.after, host["opening"])
    values = statuses(facts, trial.version)
    return dict(
        action="checked",
        case=host["case"],
        digest=host["expected"],
        offset=host["opening"]["revision"],
        revision=len(trial.after["samples"]),
        reviewer=host["reviewer"],
        epoch=host["epoch"],
        opening=host["opening"],
        **facts,
        answers=[dict(goal=g, status=s) for g, s in zip(GOALS, values, strict=True)],
    )


def _readers(trial, binding, loaded, evaluate):
    host = {k: v for k, v in trial.live.items() if k != "contract"}
    host["table"] = binding

    def authority():
        return host

    def feed():
        return trial.after

    def wire():
        return trial.live

    cold, prepared = loaded
    return {
        "direct": lambda: _direct(trial),
        "wire": lambda: decide_contract(wire, feed, cold),
        "opa": lambda: decide_table(authority, feed, cold, rego=evaluate),
        "cold": lambda: decide_table(authority, feed, cold),
        "prepared": lambda: decide_table(authority, feed, prepared),
    }


def _sample(reader, expected):
    start = perf_counter_ns()
    result = reader()
    elapsed = perf_counter_ns() - start
    if result != expected:
        raise ValueError("decision differs from trusted job records or policy binding")
    return elapsed


def _row(version, trials, store, evaluate):
    row, binding, raw, handle = _setup(version, store, evaluate)
    # Both paths perform a digest-keyed policy lookup on every read. Only
    # immutable rule data survive. Authority and evidence are rechecked each time.
    loaded = tuple({**store, binding["artifact"]: value}.__getitem__ for value in (raw, handle))
    samples = {k: [] for k in _METHODS}
    batch = []
    for trial in trials:
        readers = _readers(trial, binding, loaded, evaluate)
        common = _direct(trial)
        if (
            common["action"] != "checked"
            or [a["status"] for a in common["answers"]] != trial.expected
        ):
            raise ValueError("trusted lookup differs from held-out history labels")
        table = dict(common, table=binding)
        expected = dict(
            direct=common,
            wire=dict(common, contract=trial.live["contract"]),
            opa=table,
            cold=table,
            prepared=table,
        )
        batch.append((readers, expected))
    first, labels = batch[0]
    for key in _METHODS:
        _sample(first[key], labels[key])
    for i, (readers, expected) in enumerate(batch * _REPEATS):
        shift = i % len(_METHODS)
        for key in _METHODS[shift:] + _METHODS[:shift]:
            samples[key].append(_sample(readers[key], expected[key]))
    row["median_ns"] = {k: int(median(values)) for k, values in samples.items()}
    row["break_even"] = _break_even(row, row["median_ns"])
    return row


def measure(opa):
    """Measure full authorized decisions, excluding approval and transport."""
    evaluate = LocalOPA(opa)
    store = files()
    groups = {v: [] for v in _SIZES}
    for trial in plans():
        if trial.scenario == "aligned":
            groups[trial.version].append(trial)
    histories = [t.after["digest"] for t in groups["v1"]]
    if (
        len(histories) != _HISTORIES
        or len(set(histories)) != _HISTORIES
        or histories != [t.after["digest"] for t in groups["v2"]]
    ):
        raise ValueError("expected paired held-out histories")
    report = dict(
        engine="opa",
        histories=_HISTORIES,
        repeats=_REPEATS,
        setup_repeats=_SETUP_REPEATS,
        rows=[_row(v, trials, store, evaluate) for v, trials in groups.items()],
    )
    validate(report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opa", type=Path, help="trusted OPA v1 executable")
    print(canonical(measure(parser.parse_args().opa)))
