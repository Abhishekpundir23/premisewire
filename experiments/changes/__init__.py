"""Compare changes with complete receipt replay and two shortcuts."""

from collections import Counter
from hashlib import sha256

from premisewire import canonical, cursor, digest, pack, trace_changes

from . import stress
from .oracle import findings, replay, size, windows
from .scenarios import CORPUS, cases, stress_case


def _check(actual, expected):
    if canonical(actual) != canonical(expected):
        raise ValueError("change report differs from independent replay")


def _common(policy, goal, start, events, record):
    return dict(
        format="premisewire/changes/1",
        before_snapshot=digest(policy, start),
        after_snapshot=digest(policy, events),
        goal=goal,
        events=len(events) - len(start),
        before=record["before"],
        after=record["after"],
        evidence_changed=record["evidence_changed"],
    )


def _ordered(before, after, common, record):
    result = trace_changes(before, after, common["goal"], order=list(record["order"]))
    _check(
        result,
        dict(
            common,
            mode="ordered",
            positions=common["events"] + 1,
            orders="1",
            steps=record["steps"],
            findings=findings([record]),
        ),
    )
    return size(result)


def _alerts(paths):
    """At each start, score both shortcuts against each suffix exactly once."""
    stats = {}
    for key in paths[0]["actual"]:
        required = sum(r["actual"][key] for r in paths)
        row = {"required": required}
        for name, guess in (
            ("endpoints", paths[0]["endpoint"][key]),
            ("sorted", paths[0]["actual"][key]),
        ):
            row[name + "_missed"] = 0 if guess else required
            row[name + "_extra"] = len(paths) - required if guess else 0
        stats[key] = row
    return stats


def _window(case, start, orders):
    name, policy, events, goal, expected = case
    before, after = (policy, start), (policy, events)
    paths = [replay(policy, goal, start, path) for path in orders]
    first = paths[0]
    if any(
        r["after"] != expected
        or r["before"] != first["before"]
        or r["evidence_changed"] != first["evidence_changed"]
        for r in paths
    ):
        raise ValueError("inconsistent endpoint")
    common = _common(policy, goal, start, events, first)
    suffix = common["events"]
    vertices, edges = set(), set()
    for path in orders:
        point = frozenset()
        vertices.add(point)
        for event in path:
            edges.add((point, event.id))
            point = point.union([event.id])
            vertices.add(point)
    actual = trace_changes(before, after, goal)
    _check(
        actual,
        dict(
            common,
            mode="all",
            positions=len(vertices),
            orders=str(len(paths)),
            steps=None,
            findings=findings(paths),
        ),
    )
    ordered_bytes = sum(_ordered(before, after, common, r) for r in paths)
    work = dict(
        windows=1,
        suffix_events=suffix,
        positions=len(vertices),
        edges=len(edges),
        orders=len(paths),
        updates=len(paths) * suffix,
        ordered_input_events=len(paths) * (len(start) + len(events)),
        receipts=len(paths) * (suffix + 1),
        receipt_input_events=len(paths) * sum(range(len(start), len(events) + 1)),
    )
    lengths = dict(
        delta=len(pack(policy, events, cursor(policy, start))),
        all_report=size(actual),
        endpoints=first["endpoint_bytes"],
        order_ids=sum(size(r["order"]) for r in paths),
        ordered_reports=ordered_bytes,
        receipt_sequences=sum(r["receipt_bytes"] for r in paths),
    )
    return dict(
        case=name,
        goal=goal,
        start=[e.id for e in start],
        findings=actual["findings"],
        alerts=_alerts(paths),
        work=work,
        bytes=lengths,
    )


def _stress():
    _, policy, events, goal, final = stress_case()
    counts = stress.expected(events)
    before, after = (policy, ()), (policy, events)
    by_id = {e.id: e for e in events}
    conflict = counts["findings"]["conflict"]
    for choice in ("yes", "no"):
        path = tuple(by_id[key] for key in conflict[choice])
        record = replay(policy, goal, (), path)
        if record["after"] != final or record["actual"]["conflict"] != (choice == "yes"):
            raise ValueError("incorrect conflict witness")
        common = _common(policy, goal, (), events, record)
        _ordered(before, after, common, record)
    actual = trace_changes(before, after, goal)
    _check(actual, dict(common, **counts, mode="all", steps=None))
    return dict(**counts, events=len(events), report_bytes=size(actual))


def _summarize(rows):
    def totals(items):
        total = Counter()
        for item in items:
            total.update(item)
        return dict(total)

    keys = rows[0]["findings"]
    return dict(
        work=totals(row["work"] for row in rows),
        bytes=totals(row["bytes"] for row in rows),
        alerts={k: totals(row["alerts"][k] for row in rows) for k in keys},
        outcomes={k: dict(Counter(row["findings"][k]["result"] for row in rows)) for k in keys},
    )


def study(*, details=False):
    fixtures = list(cases())
    if len(fixtures) != 60 or len({row[0] for row in fixtures}) != 60:
        raise ValueError("expected 60 different synthetic histories")
    rows = [_window(c, start, orders) for c in fixtures for start, orders in windows(c[2])]
    stress_result = _stress()
    result = dict(
        corpus_sha256=sha256(CORPUS.read_bytes()).hexdigest(),
        empty=_summarize([row for row in rows if not row["start"]]),
        saved=_summarize([row for row in rows if row["start"]]),
        stress=stress_result,
    )
    if details:
        result["windows"] = rows
    else:
        stress_result["findings"] = {k: v["count"] for k, v in stress_result["findings"].items()}
    return result
