"""Recompute routing outcomes, positional sensitivity and observed costs offline."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from premisewire import canonical
from premisewire.protocol import decode

from .study import (
    ACTIONS,
    ARMS,
    LETTERS,
    MODELS,
    PACKAGES,
    ROTATIONS,
    fingerprint,
    questions,
    schedule,
)


def _cost(values):
    return {"total_us": sum(values), "median_us": int(median(values))}


def _metrics(gold, answers):
    pairs = list(zip(gold, answers, strict=True))
    return {
        "total": len(pairs),
        "correct": sum(y == p for y, p in pairs),
        "abstain": answers.count("abstain"),
        "missed_review": sum(y != "keep" and p == "keep" for y, p in pairs),
        "review_required": sum(y != "keep" for y in gold),
        "false_support": sum(
            y not in ("keep", "refresh") and p in ("keep", "refresh") for y, p in pairs
        ),
        "unsupported": sum(y not in ("keep", "refresh") for y in gold),
        "confusion": {
            label: dict(Counter(p for y, p in pairs if y == label)) for label in ACTIONS[:-1]
        },
    }


def _balanced(rounds):
    """Sum the same semantic label across every slot. Abstain on a shared maximum."""
    scores = {label: sum(row[label] for row in rounds) for label in ACTIONS}
    winners = [label for label, value in scores.items() if value == max(scores.values())]
    return winners[0] if len(winners) == 1 else "abstain"


def _validate(archive, qs, tasks):
    if not isinstance(archive, dict) or set(archive) != {
        "study",
        "model",
        "packages",
        "host_us",
        "predictions",
    }:
        raise ValueError("expected a receiver archive")
    if archive["study"] != fingerprint() or archive["model"] not in MODELS.values():
        raise ValueError("study or checkpoint mismatch")
    if archive["packages"] != PACKAGES:
        raise ValueError("unexpected package versions")
    hosts = archive["host_us"]
    if not isinstance(hosts, dict) or set(hosts) != {q.key for q in qs}:
        raise ValueError("missing or extra host records")
    for q in qs:
        timing = hosts[q.key]
        if (
            not isinstance(timing, dict)
            or timing.keys() != q.host_us.keys()
            or any(type(t) is not int or t < 0 for t in timing.values())
        ):
            raise ValueError("invalid host measurements")
    rows = archive["predictions"]
    if not isinstance(rows, list) or len(rows) != len(tasks):
        raise ValueError("wrong number of predictions")
    for task, row in zip(tasks, rows, strict=True):
        if not isinstance(row, list) or len(row) != 4 or row[0] != task.key:
            raise ValueError("wrong prompt digest, order or fields")
        _, logits, tokens, micros = row
        if (
            not isinstance(logits, list)
            or len(logits) != len(ACTIONS)
            or any(type(v) is not int or abs(v) >= 2**53 for v in logits)
        ):
            raise ValueError("invalid choice scores")
        if type(tokens) is not int or tokens <= 0 or type(micros) is not int or micros < 0:
            raise ValueError("invalid cost")


def _summarize(rows, gold):
    calls = [action for row in rows for action in row["answers"]]
    targets = [label for label in gold for _ in ROTATIONS]
    return {
        "pooled": _metrics(targets, calls),
        "by_order": [_metrics(gold, [row["answers"][r] for row in rows]) for r in ROTATIONS],
        "balanced": _metrics(gold, [row["balanced"] for row in rows]),
        "all_correct": sum(
            all(v == expected for v in row["answers"])
            for expected, row in zip(gold, rows, strict=True)
        ),
        "unstable": sum(len(set(row["answers"])) > 1 for row in rows),
        "positions": dict(Counter(letter for row in rows for letter in row["letters"])),
    }


def score(archive):
    qs = questions()
    tasks = schedule(qs)
    _validate(archive, qs, tasks)
    readings = defaultdict(dict)
    cost = defaultdict(list)
    counts = Counter()
    prompts = defaultdict(set)
    for task, (_, logits, tokens, micros) in zip(tasks, archive["predictions"], strict=True):
        index = logits.index(max(logits))
        tie = logits.count(logits[index]) > 1
        readings[task.case, task.arm][task.rotation] = (
            "abstain" if tie else task.options[index],
            "-" if tie else LETTERS[index],
            dict(zip(task.options, logits, strict=True)),
        )
        cost[task.arm].append(micros)
        counts[task.arm] += tokens
        prompts[task.arm].add(task.text)

    rows = []
    for q in qs:
        row = {"case": q.key, "workflow": q.workflow, "expected": q.expected, "status": q.status}
        for arm in ARMS:
            options = [readings[q.key, arm][r] for r in ROTATIONS]
            row[arm] = {
                "answers": [o[0] for o in options],
                "letters": "".join(o[1] for o in options),
                "balanced": _balanced([o[2] for o in options]),
            }
        rows.append(row)
    gold = [q.expected for q in qs]
    arms = {}
    for arm in ARMS:
        arms[arm] = {
            **_summarize([r[arm] for r in rows], gold),
            "cost": {
                "calls": len(cost[arm]),
                "unique": len(prompts[arm]),
                "tokens": counts[arm],
                **_cost(cost[arm]),
            },
        }
    pairs = {}
    for other in ("history", "summary", "mcp"):
        wins = losses = 0
        for row in rows:
            for left, right in zip(row["trace"]["answers"], row[other]["answers"], strict=True):
                wins += left == row["expected"] != right
                losses += left != row["expected"] == right
        pairs[other] = dict(trace_only=wins, other_only=losses)
    return {
        "study": archive["study"],
        "model": archive["model"]["repo"],
        "arms": arms,
        "paired_with_trace": pairs,
        "followup": _metrics(gold, [q.deterministic for q in qs]),
        "conventional": _metrics(gold, [q.conventional for q in qs]),
        "host": {k: _cost([t[k] for t in archive["host_us"].values()]) for k in qs[0].host_us},
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--details",
        action="store_true",
        help="include individual cases and choices for all six menus",
    )
    args = parser.parse_args()
    result = score(decode(args.archive.read_bytes()))
    if not args.details:
        del result["cases"]
        for data in result["arms"].values():
            data["by_order"] = [
                {k: v for k, v in item.items() if k != "confusion"} for item in data["by_order"]
            ]
    print(canonical(result))


if __name__ == "__main__":
    main()
