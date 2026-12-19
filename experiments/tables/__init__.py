"""Check a compiled table against two revisions, real job labels and manual Wire rules."""

from hashlib import sha256
from itertools import product
from pathlib import Path

from integrations.opa.adapter import GOALS, LocalOPA
from premisewire import WireError
from premisewire.decision_table import (
    compile_table,
    decide_table,
    offer_table,
    prepare_table,
    verify_table,
)
from premisewire.review_contract import decide_contract

from ..contracts.scenarios import PINS, approval, files, fixture, statuses
from ..interval.corpus import cases

# Pinned independently from the local application table. An OPA build that
# differs from these approved examples must fail before any review.
ARTIFACTS = {
    "v1": "50d58567f8d178db003dd5c88088c29323d20334dc95107205ffcb5b720260b4",
    "v2": "63c1ef945c1cb9abae8719160ebe7cf6db9ef676c0f0d6084c2a43e89e8a0972",
}


def binding(version):
    return dict(artifact=ARTIFACTS[version], rego=PINS[version]["rego"], goals=list(GOALS))


def host(case, version):
    original = approval(case.feed, case.opening, version)
    original.pop("contract")
    return dict(original, grant=case.grant, table=binding(version))


def artifacts(evaluate):
    store = files()
    for v, pin in ARTIFACTS.items():
        source = PINS[v]["rego"]
        raw = compile_table(store[source], rego_pin=source, goals=list(GOALS), evaluate=evaluate)
        if sha256(raw).hexdigest() != pin:
            raise ValueError("compiled bytes differ from approved table")
        store[pin] = raw
    return store


def _rows(tables):
    rows = []
    for triple in product(("yes", "no", "unknown"), repeat=3):
        facts = dict(zip(("current", "continuous", "citation"), triple, strict=True))
        row = dict(key="".join(x[0].upper() for x in triple))
        for v, table in tables.items():
            result = table.evaluate(facts)
            row[v] = [result[goal] for goal in GOALS]
            if row[v] != statuses(facts, v):
                raise ValueError("table and independent release conditions disagree")
        rows.append(row)
    return rows


def _check(case, v, store, prepared, evaluate):
    approved = host(case, v)

    def feed():
        return case.feed

    def cached(pin):
        if pin != approved["table"]["artifact"]:
            raise ValueError("unexpected artifact")
        return prepared

    args = (lambda: approved, feed, store.__getitem__)
    cold = decide_table(*args)
    warm = decide_table(args[0], feed, cached)
    stamp = offer_table(*args, rego=evaluate)
    result = verify_table(stamp, args[0], feed, cached)
    wire = decide_contract(lambda: approval(case.feed, case.opening, v), feed, store.__getitem__)
    if cold != warm or result != warm or wire["answers"] != warm["answers"]:
        raise ValueError("application readers disagree")
    answers = [a["status"] for a in result["answers"]]
    if answers != statuses(case.truth, v):
        raise ValueError("decision differs from raw job labels")
    return answers, stamp


def study(opa: Path | None = None):
    evaluate = fixture if opa is None else LocalOPA(opa)
    store = artifacts(evaluate)
    tables = {v: prepare_table(store[pin], binding(v)) for v, pin in ARTIFACTS.items()}
    versions = {
        v: dict(artifact=pin, rego=PINS[v]["rego"], bytes=len(store[pin]))
        for v, pin in ARTIFACTS.items()
    }
    changed = rejected = histories = 0
    for case in cases():
        if case.split != "test" or case.grant != "both":
            continue
        histories += 1
        old, stamp = _check(case, "v1", store, tables["v1"], evaluate)
        current, _ = _check(case, "v2", store, tables["v2"], evaluate)
        changed += int(old != current)
        try:
            verify_table(
                stamp,
                lambda case=case: host(case, "v2"),
                lambda case=case: case.feed,
                store.__getitem__,
            )
        except WireError as error:
            if str(error) != "table delivery differs":
                raise
            rejected += 1
    if (histories, changed, rejected) != (72, 33, 72):
        raise ValueError("unexpected decision or stale receipt count")
    return dict(
        engine="fixture" if opa is None else "opa",
        goals=list(GOALS),
        rows=_rows(tables),
        versions=versions,
        histories=histories,
        changed=changed,
        unchanged=histories - changed,
        rejected=rejected,
    )
