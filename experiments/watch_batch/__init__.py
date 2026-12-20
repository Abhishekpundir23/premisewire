"""Paired trials of incremental, batch and automatic watch evaluation."""

from collections import Counter
from hashlib import sha256
from pathlib import Path

from premisewire import Watch, canonical, receipt

from ..journal.schedules import require
from .reference import expected
from .routes import SCHEDULES, build

METHODS = ("incremental", "batch", "auto")
PLAN = "66dfbadfed17749023dcfe412bcffb70fae7cb4ee2a141cb54dfadabfe1f1940"


def verify_plan():
    stamp = sha256(Path(__file__).with_name("PLAN.md").read_bytes()).hexdigest()
    require(stamp == PLAN, "the frozen watch plan changed")


def check(output, key):
    require(output[0] == key.report, "watch report differs from full replay")
    require(output[1] == key.receipts, "watched receipts differ from replay")


def read(watch, report):
    return report, {g: watch.receipt(g) for g in watch.goals}


def prepare(spec):
    """Verify every delivery, including an incremental correction to each retained view."""
    case = build(spec)
    base, end, later = case.opening, case.closing, case.later
    saved = Watch(base, case.goals)
    first = expected(spec, case, base, end)
    correction = expected(spec, case, end, later)
    require(saved.plan(end, target=end.pin) == first.plan, "selection differs from frozen rule")
    opening = {g: receipt(case.policy, base.events, g) for g in case.goals}
    extra = later.update(end.pin)
    for reuse in (True, False):
        data = end.update(base.pin, cached=reuse)
        cache = end.events if reuse else None
        for method in METHODS:
            current, report = saved.advance(data, target=end.pin, cache=cache, strategy=method)
            check(read(current, report), first)
            last, change = current.advance(extra, target=later.pin, strategy="incremental")
            check(read(last, change), correction)
            require(current.pin == end.pin and last.pin == later.pin, "wrong closing journal")
            check(read(current, report), first)
    require({g: saved.receipt(g) for g in case.goals} == opening, "opening changed")
    return saved, end, first


def trial(spec):
    start, end, key = prepare(spec)
    report = key.report
    changes = [change for step in report["steps"] for change in step["changes"].values()]
    counts = dict(
        goals=spec.routes,
        publications=len(report["steps"]),
        events=report["events"],
        gaps=sum(s["kind"] == "gap" for s in report["steps"]),
        potential=key.plan["potential"],
        rules=report["work"]["rules"],
        hashed=report["work"]["hashed"],
        verdicts=sum(x["change"] == "verdict" for x in changes),
        evidence=sum(x["change"] == "evidence" for x in changes),
        returns=sum(a["findings"]["returned"] == "yes" for a in report["answers"].values()),
        unknown=sum(
            v == "unknown" for a in report["answers"].values() for v in a["findings"].values()
        ),
    )
    stamp = sha256(canonical([report, key.receipts]).encode()).hexdigest()
    return dict(
        name=spec.name,
        plan=key.plan,
        counts=counts,
        sha256=stamp,
        update_bytes=len(end.update(start.pin)),
    )


def study(*, details=False):
    verify_plan()
    rows = [trial(spec) for spec in SCHEDULES]
    counts = Counter()
    for row in rows:
        counts.update(row["counts"])
    result = dict(
        plan=PLAN,
        trials=len(rows),
        selected=Counter(r["plan"]["strategy"] for r in rows),
        totals=counts,
    )
    if details:
        result["cases"] = rows
    return result
