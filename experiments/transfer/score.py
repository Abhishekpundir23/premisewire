"""Rebuild the answer key and score every request using the standard library only."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from premisewire import canonical
from premisewire.protocol import decode

from .agreement import agreement
from .checkers import conventional, replay
from .study import LETTERS, MODELS, ORDERS, READINGS, VERDICTS, fingerprint, schedule


def metrics(rows, arm):
    """Invalid answers and abstentions count against unconditional accuracy."""
    return {
        "total": len(rows),
        "correct": sum(r[arm] == r["expected"] for r in rows),
        "answered": sum(r[arm] in VERDICTS for r in rows),
        "invalid": sum(r[arm] == "invalid" for r in rows),
        "abstain": sum(r[arm] == "abstain" for r in rows),
        "non_support": sum(r["expected"] != "supported" for r in rows),
        "false_support": sum(r[arm] == "supported" and r["expected"] != "supported" for r in rows),
    }


def _tags(trial):
    """Gold cohorts overlap. Disagreement means both signs remain from distinct writers."""
    by_subject = defaultdict(set)
    withdrawn = {
        r["ref"]
        for r, label in zip(trial.reports, trial.labels, strict=True)
        if label == "withdraw"
    }
    for row, label in zip(trial.reports, trial.labels, strict=True):
        if row["id"] not in withdrawn and label in ("yes", "no"):
            by_subject[row["atom"]].add((row["id"].split(":")[0], label))
    result = [trial.policy.name]
    for label in ("unclear", "withdraw"):
        if label in trial.labels:
            result.append(label)
    if any(a != b and x != y for votes in by_subject.values() for a, x in votes for b, y in votes):
        result.append("disagreement")
    return result


def _decode_rows(tasks, rows):
    """A missing, reordered or substituted prediction invalidates the whole run."""
    if not isinstance(rows, list) or len(tasks) != len(rows):
        raise ValueError("wrong number of predictions")
    answers, cost = {}, {}
    timing = defaultdict(list)
    tokens = Counter()
    for task, entry in zip(tasks.values(), rows, strict=True):
        if not isinstance(entry, list) or len(entry) != 4:
            raise ValueError("expected a prediction record")
        key, letter, length, micros = entry
        if key != task.key or letter not in tuple(LETTERS):
            raise ValueError("wrong prompt digest, order or choice")
        if type(length) is not int or length <= 0 or type(micros) is not int or micros < 0:
            raise ValueError("invalid token count or elapsed time")
        timing[task.arm].append(micros)
        tokens[task.arm] += length
        answers[key] = task.options[LETTERS.index(letter)]
    for arm, times in timing.items():
        cost[arm] = {
            "calls": len(times),
            "input_tokens": tokens[arm],
            "total_us": sum(times),
            "median_us": int(median(times)),
        }
    return answers, cost


def _score_order(order, records):
    tasks, trials = schedule(order)
    answers, cost = _decode_rows(tasks, records)
    rows = []
    unique = {}
    for t in trials:
        labels = [answers[task.key] for task in t.extraction]
        for task, gold in zip(t.extraction, t.labels, strict=True):
            unique[task.key] = (gold, answers[task.key])
        left = conventional(t.policy, t.reports, labels, t.goal)
        right = replay(t.policy, t.reports, labels, t.goal)
        rows.append(
            {
                "case": t.name,
                "expected": t.expected,
                "tags": _tags(t),
                "direct": answers[t.direct.key],
                "conventional": left,
                "replay": right,
                "labels": labels,
                "all_labels_correct": labels == t.labels,
            }
        )

    def compare(group):
        return {arm: metrics(group, arm) for arm in ("direct", "conventional", "replay")}

    results = {
        "cost": cost,
        "overall": compare(rows),
        "cohorts": {
            tag: compare([r for r in rows if tag in r["tags"]])
            for tag in sorted({tag for r in rows for tag in r["tags"]})
        },
        "checker_disagreements": [r["case"] for r in rows if r["conventional"] != r["replay"]],
        "only_direct_correct": sum(r["direct"] == r["expected"] != r["replay"] for r in rows),
        "only_replay_correct": sum(r["replay"] == r["expected"] != r["direct"] for r in rows),
        "all_labels_correct": sum(r["all_labels_correct"] for r in rows),
        "correct_despite_label_error": sum(
            r["replay"] == r["expected"] and not r["all_labels_correct"] for r in rows
        ),
        "reports": sum(len(t.reports) for t in trials),
        "unique_extractions": len(unique),
        "label_matches": sum(gold == label for gold, label in unique.values()),
        "label_confusion": {
            gold: dict(Counter(label for actual, label in unique.values() if actual == gold))
            for gold in READINGS
        },
    }
    return results, rows, trials


def score(archive):
    if archive["study"] != fingerprint() or archive["model"] not in MODELS.values():
        raise ValueError("study or checkpoint mismatch")
    if set(archive["predictions"]) != set(ORDERS):
        raise ValueError("both option orders are required")
    primary, rows, trials = _score_order("primary", archive["predictions"]["primary"])
    rotated, other, _ = _score_order("rotated", archive["predictions"]["rotated"])
    paired = []
    for t, a, b in zip(trials, rows, other, strict=True):
        result = agreement(t.policy, t.reports, a["labels"], b["labels"], t.goal)
        paired.append(
            {
                "case": t.name,
                "expected": t.expected,
                "primary": a,
                "rotated": b,
                **result,
            }
        )
    return {
        "model": archive["model"]["repo"],
        "study": archive["study"],
        "packages": archive["packages"],
        "primary": primary,
        "rotated": rotated,
        "changes": {
            "direct": sum(r["primary"]["direct"] != r["rotated"]["direct"] for r in paired),
            "replay": sum(r["primary"]["replay"] != r["rotated"]["replay"] for r in paired),
            "report_labels": sum(
                x != y
                for r in paired
                for x, y in zip(r["primary"]["labels"], r["rotated"]["labels"], strict=True)
            ),
        },
        "agreement": {arm: metrics(paired, arm) for arm in ("strict", "endpoints", "mixed")},
        "mixed_histories": sum(r["evaluated"] for r in paired),
        "hidden_splits": [
            r["case"] for r in paired if r["endpoints"] != "abstain" and r["mixed"] == "abstain"
        ],
        "cases": paired,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--details", action="store_true", help="include all case verdicts and labels"
    )
    args = parser.parse_args()
    report = score(decode(args.archive.read_bytes()))
    if not args.details:
        del report["cases"]
    print(canonical(report))


if __name__ == "__main__":
    main()
