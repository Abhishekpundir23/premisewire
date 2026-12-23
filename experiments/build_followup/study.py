"""Compare follow-up policies on the frozen residual first answers."""

import json
from collections import Counter, defaultdict

from premisewire import explain_build, pin_build

from ..build_answer.records import archive_rows
from ..build_explanation.cases import STAMP, pairs, stamp
from ..build_explanation.reference import first_seen
from ..journal.schedules import require
from .reference import Choice, choices, pairs_in, realizations


def score(choice, *, small):
    """Count both possible relations and possible ordered pairs of histories."""
    stats = Counter(cases=1, positions=choice.additional)
    for outcome in choice.outcomes.values():
        result = outcome["evidence"]
        stats[result] += 1
        if small:
            equal = outcome["shared"]
            unequal = pairs_in(outcome) - equal
            require(result != "same" or not unequal, "false match")
            require(result != "different" or not equal, "false difference")
            prefix = "open_" if result == "uncertain" else "resolved_"
            stats[prefix + "equal"] += equal
            stats[prefix + "unequal"] += unequal
    stats[("none", "one", "two", "all")[3 - stats["uncertain"]]] = 1
    return stats


def kind(first, candidate):
    q = candidate.question
    overlap = len(set(q["jobs"]) & set(first["jobs"]))
    if overlap == 2:
        require(q["side"] != first["side"], "repeated first record")
        return "other_original"
    desk = "same" if q["side"] == first["side"] else "other"
    return desk + ("_overlap" if overlap else "_disjoint")


def compare(first, candidates, n):
    small = n <= 6
    selected = min(candidates, key=Choice.rank)
    stats = dict(
        available=score(candidates[0], small=small),
        chosen=score(selected, small=small),
    )
    full = Counter(cases=1, positions=2 * n - 2)
    if small:
        initial = first["updated"]
        full["resolved_equal"] = initial["shared"]
        full["resolved_unequal"] = pairs_in(initial) - initial["shared"]
    stats["full"] = full
    stats["chosen_" + kind(first["question"], selected)] = stats["chosen"]
    same, new = [], []
    for c in candidates:
        if kind(first["question"], c) == "other_original":
            same.append(c)
        else:
            new.append(c)
    if same and new:
        stats["both_original"] = score(same[0], small=small)
        stats["both_new"] = score(min(new, key=Choice.rank), small=small)
    elif same:
        stats["only_original"] = stats["chosen"]
    else:
        stats["only_new"] = stats["chosen"]
    return selected, stats


def cases():
    samples = list(pairs())
    require(len(samples) == 1024 and stamp(samples) == STAMP, "frozen sample digest")
    complete = 0
    for _, name, a, b in samples:
        series = a["captures"], b["captures"]
        modes = dict(left_mode=a["mode"], right_mode=b["mode"])
        host = pin_build(*series, **modes)
        report = explain_build(*series, expected=host)
        for trial in archive_rows(report, a, b)[:3]:
            complete += 1
            first = json.loads(trial["packet"])
            if first["updated"]["evidence"] != "uncertain":
                continue
            candidates = choices((a, b), first)
            selected, stats = compare(first, candidates, len(first_seen(series[0])))
            trials = list(realizations(trial, selected, len(candidates)))
            fixture = dict(name=name, series=series, modes=modes, trials=trials)
            yield (report["context"], first["answer"]), stats, fixture
    require(complete == 897, "unexpected complete first answers")


def measure():
    all_cases, distinct = defaultdict(Counter), defaultdict(Counter)
    seen, rows = set(), []
    largest = {}
    for key, stats, row in cases():
        full = stats["full"]
        weight = full["resolved_equal"] + full["resolved_unequal"]
        if weight > largest.get("pairs", 0):
            largest = dict(name=row["name"], pairs=weight, **stats)
        for label, counts in stats.items():
            all_cases[label].update(counts)
            if key not in seen:
                distinct[label].update(counts)
        seen.add(key)
        rows.append(row)
    require(len(rows) == 225 and len(seen) == 199, "unexpected remaining first answers")
    full = all_cases["full"]
    require(full["resolved_equal"] == 518 and full["resolved_unequal"] == 468698, "lost pairs")
    return dict(inputs=STAMP, totals=all_cases, distinct=distinct, largest=largest), rows
