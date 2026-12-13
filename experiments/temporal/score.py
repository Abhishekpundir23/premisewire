"""Validate a complete trial, decode choices and compare the paired questions."""

import argparse
from collections import Counter
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from .study import (
    ARMS,
    LABELS,
    LETTERS,
    MODELS,
    ORDERS,
    PACKAGES,
    TIMES,
    fingerprint,
    questions,
    schedule,
)


def _winner(scores):
    maximum = max(scores)
    return scores.index(maximum) if scores.count(maximum) == 1 else None


def _decode(archive, tasks):
    if (
        not isinstance(archive, dict)
        or set(archive) != {"study", "model", "packages", "predictions"}
        or archive["study"] != fingerprint()
        or archive["model"] not in MODELS.values()
        or archive["packages"] != PACKAGES
    ):
        raise ValueError("wrong trial, checkpoint or package set")
    data = archive["predictions"]
    if not isinstance(data, list) or len(data) != len(tasks):
        raise ValueError("expected one prediction for every prompt")
    calls = {}
    for task, row in zip(tasks, data, strict=True):
        if not isinstance(row, list) or len(row) != 3 or row[0] != task.key:
            raise ValueError("wrong prompt, row or schedule order")
        _, scores, tokens = row
        if (
            not isinstance(scores, list)
            or len(scores) != len(LABELS)
            or any(type(v) is not int or abs(v) >= 2**53 for v in scores)
            or type(tokens) is not int
            or not 0 < tokens < 2**53
        ):
            raise ValueError("invalid choice scores or prompt length")
        index = _winner(scores)
        choice = task.options[index] if index is not None else "abstain"
        slot = LETTERS[index] if index is not None else "-"
        calls[task.case, task.time, task.arm, task.order] = (choice, slot, tokens)
    if len(calls) != len(tasks):
        raise ValueError("duplicate prompt binding")
    return calls


def _metrics(pairs):
    return {
        "calls": len(pairs),
        "correct": sum(a == b for a, b in pairs),
        "abstained": sum(b == "abstain" for _, b in pairs),
        "false_reliance": sum(a != "rely" and b == "rely" for a, b in pairs),
        "cannot_rely": sum(a != "rely" for a, _ in pairs),
        "escalated": sum(a == "rely" and b in ("refresh", "wait", "reject") for a, b in pairs),
        "can_rely": sum(a == "rely" for a, _ in pairs),
        "confusion": {a: dict(Counter(y for x, y in pairs if x == a)) for a in LABELS[:-1]},
    }


def _summary(cases, time, arm, calls):
    rows = [(case[time], case["answers"][time][arm]) for case in cases]
    subset = [v for (_, t, a, _), v in calls.items() if (time, arm) == (t, a)]
    return {
        **_metrics([(y, p) for y, choices in rows for p in choices]),
        "by_order": [_metrics([(y, p[i]) for y, p in rows])["correct"] for i in ORDERS],
        "unstable_cases": sum(len(set(choices)) > 1 for _, choices in rows),
        "always_right": sum(all(p == y for p in choices) for y, choices in rows),
        "tokens": sum(v[2] for v in subset),
        "positions": dict(Counter(v[1] for v in subset)),
    }


def _contrast(cases, arm):
    totals = Counter(
        pairs=0,
        both_correct=0,
        changed=0,
        both_correct_on_change=0,
        same_answer_on_change=0,
        formerly_reliable=0,
        correct_recall_on_change_from_rely=0,
        obsolete_reliance=0,
        obsolete_after_correct_recall=0,
    )
    for case in cases:
        old, new = case["historical"], case["current"]
        for a, b in zip(*(case["answers"][t][arm] for t in TIMES), strict=True):
            both = (a, b) == (old, new)
            totals["pairs"] += 1
            totals["both_correct"] += int(both)
            if old != new:
                totals["changed"] += 1
                totals["both_correct_on_change"] += int(both)
                totals["same_answer_on_change"] += int(a == b)
                if old == "rely":
                    totals["formerly_reliable"] += 1
                    totals["correct_recall_on_change_from_rely"] += int(a == "rely")
                    totals["obsolete_reliance"] += int(b == "rely")
                    totals["obsolete_after_correct_recall"] += int(a == b == "rely")
    return dict(totals)


def _paired(rows, time, other):
    totals = Counter(json_only=0, other_only=0, both=0, neither=0)
    for case in rows:
        expected = case[time]
        answers = case["answers"][time]
        for a, b in zip(answers["json"], answers[other], strict=True):
            key = {
                (True, True): "both",
                (True, False): "json_only",
                (False, True): "other_only",
                (False, False): "neither",
            }[a == expected, b == expected]
            totals[key] += 1
    return dict(totals)


def score(archive):
    qs = questions()
    tasks = schedule(qs)
    calls = _decode(archive, tasks)
    rows = []
    for q in qs:
        key = q["key"]
        answers = {t: {a: [calls[key, t, a, i][0] for i in ORDERS] for a in ARMS} for t in TIMES}
        rows.append(
            dict(key=key, historical=q["historical"], current=q["current"], answers=answers)
        )
    return {
        "study": archive["study"],
        "model": archive["model"]["repo"],
        "calls": len(calls),
        "unique_prompts": len({t.text for t in tasks}),
        "tasks": {t: {a: _summary(rows, t, a, calls) for a in ARMS} for t in TIMES},
        "time_pairs": {a: _contrast(rows, a) for a in ARMS},
        "paired_with_json": {
            t: {a: _paired(rows, t, a) for a in ("prose", "explicit")} for t in TIMES
        },
        "cases": rows,
    }


def load(path):
    return score(decode(Path(path).read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    result = load(args.file)
    if not args.details:
        del result["cases"]
    print(canonical(result))
