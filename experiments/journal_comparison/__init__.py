"""Compare trusted histories, a release application and a second implementation."""

from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from subprocess import run

from premisewire import canonical, compare_journals, verify_comparison
from premisewire.protocol import decode

from ..journal.schedules import reject, require

SIDES = ("left", "right")
AXES = ("evidence", "verdict")


def _altered(report):
    text = canonical(report)
    yield text + "\n"
    yield text[:-1]
    yield text.replace("{", '{"format":null,', 1)
    yield canonical(dict(report, goal="other"))
    for side in SIDES:
        row = report[side]
        yield canonical({**report, side: dict(row, steps=True)})
        yield canonical({**report, side: dict(row, gaps=[] if row["gaps"] else [1])})
        yield canonical({**report, side: dict(row, receipt="0" * 64)})
    for key in report["records"]:
        bad = deepcopy(report)
        bad["records"][key]["count"] += 1
        yield canonical(bad)
    for key in ("publication", *AXES):
        bad = deepcopy(report)
        if key in AXES:
            axis = bad[key]
            axis["result"] = "same" if axis["result"] != "same" else "different"
            yield canonical(bad)
            bad = deepcopy(report)
            first = bad[key]["first"]
        else:
            first = bad[key]
        if first:
            row = first["left"] or first["right"]
            if key in AXES:
                row["added"].append("stranger:1")
            else:
                row["events"].reverse()
                row["events"].append("stranger:1")
            yield canonical(bad)


def exchange(policy, left, right, goal, *, faults=True):
    pins = dict(left_target=left.pin, right_target=right.pin)
    args = (left, right, goal)
    report = compare_journals(*args, **pins)
    data = canonical(report).encode()
    require(verify_comparison(data, *args, **pins) == report, "local verification differs")
    for key in pins:
        reject(verify_comparison, data, *args, **{**pins, key: "0" * 64})
    invalid = list(_altered(report)) if faults else []
    for item in invalid:
        reject(verify_comparison, item.encode(), *args, **pins)

    def desk(journal):
        return dict(receiver=journal.receiver, update=journal.update().hex())

    row = dict(
        policy=asdict(policy),
        left=desk(left),
        right=desk(right),
        goal=goal,
        packet=data.decode(),
        invalid=invalid,
        **pins,
    )
    return row, report


def peers(rows):
    worker = Path(__file__).with_name("peer.mjs")
    response = run(
        ["node", str(worker)], input=canonical(rows).encode(), timeout=90, capture_output=True
    )
    if response.returncode:
        raise ValueError(response.stderr[:1200].decode(errors="replace"))
    for row, result in zip(rows, decode(response.stdout), strict=True):
        require(
            result == dict(packet=row["packet"], refused=len(row["invalid"]) + 2), "peers disagree"
        )


def references(report):
    """Every distinct (desk, ID) directly cited by the report, including raw groups."""
    result = {s: set() for s in SIDES}
    for side in SIDES:
        for field in (side + "_only", "forks"):
            if key := report["records"][field]["first"]:
                result[side].add(key)
        if (cut := report["publication"]) and cut[side]:
            result[side].update(cut[side]["events"])
        for key in AXES:
            if (first := report[key]["first"]) and (row := first[side]):
                result[side].update(row["added"])
                for removal in row["withdrawn"]:
                    result[side].update(removal.values())
    return {s: sorted(ids) for s, ids in result.items()}


def study():
    from .cases import cases

    rows = []
    totals = Counter()
    outcomes = {k: Counter() for k in AXES}
    methods = {
        k: {m: Counter() for m in ("closing", "inventory", "application", "comparison")}
        for k in AXES
    }
    counts = []
    for case in cases():
        row, report = exchange(case.policy, case.left, case.right, case.goal)
        expected = case.expected
        require(canonical({k: report[k] for k in expected}) == canonical(expected), case.name)
        rows.append(row)
        inventory = any(t["count"] for t in report["records"].values())
        for key, field in zip(AXES, ("receipt", "after"), strict=True):
            gold = expected[key]["result"]
            outcomes[key][gold] += 1
            answers = dict(
                closing="different" if report["left"][field] != report["right"][field] else "same",
                inventory="different" if inventory else "same",
                application=gold,
                comparison=report[key]["result"],
            )
            for name, answer in answers.items():
                methods[key][name].update(
                    correct=answer == gold,
                    false_match=answer == "same" and gold == "different",
                    false_alarm=answer == "different" and gold == "same",
                    overconfident=answer != "uncertain" and gold == "uncertain",
                )
        ids = references(report)
        size = sum(map(len, ids.values()))
        counts.append(size)
        for side in SIDES:
            known = {e.id for e in getattr(case, side).events}
            require(set(ids[side]) <= known, "unknown citation")
        totals.update(
            histories=1,
            refusals=len(row["invalid"]) + 2,
            packet_bytes=len(row["packet"].encode()),
            references=size,
            events=len(case.left.events) + len(case.right.events),
            identical_records=not inventory,
            equal_receipts=report["left"]["receipt"] == report["right"]["receipt"],
            different_publications=report["publication"] is not None,
        )
    peers(rows)
    return dict(
        **totals,
        outcomes=outcomes,
        methods=methods,
        max_references=max(counts),
        digest=sha256(canonical(rows).encode()).hexdigest(),
    )
