"""Read archived model outputs and reconstruct all outcomes with the standard library."""

import argparse
import csv
import itertools
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from ..transfer import study
from ..transfer.checkers import conventional, replay
from .design import (
    CANONICAL,
    CORPORA,
    DIRECT,
    LETTERS,
    MODELS,
    ROOT,
    cells,
    fingerprint,
    meaning,
    prompts,
    trials,
)
from .serial import primary_checks, spot_checks

AGGREGATE = "pooled"
SCHEMES = (*CANONICAL, AGGREGATE)
SUPPORTED = "supported"


def winner(scores):
    return max(range(5), key=scores.__getitem__)


def pooled(task, grid):
    """Sum raw scores for each meaning over standard-letter orders. Abstain on ties."""
    sums = [sum(grid[m, 0][(j - m) % 5] for m in range(5)) for j in range(5)]
    i = winner(sums)
    return task.options[i] if sums.count(sums[i]) == 1 else "abstain"


def decode_scores(task, grid):
    labels = {cell: meaning(task, cell, winner(row)) for cell, row in grid.items()}
    labels[AGGREGATE] = pooled(task, grid)
    return labels


def checked(row, key, count):
    if not isinstance(row, list) or len(row) != 3 or row[0] != key:
        raise ValueError("wrong question or prompt order")
    _, length, scores = row
    if (
        type(length) is not int
        or length <= 0
        or not isinstance(scores, list)
        or len(scores) != count
    ):
        raise ValueError("bad token or layout count")
    for values in scores:
        if (
            not isinstance(values, list)
            or len(values) != 6
            or type(values[5]) is not bool
            or any(type(v) not in (float, int) or not math.isfinite(v) for v in values[:5])
        ):
            raise ValueError("invalid score")
    return length, scores


def archive(folder, model, serial=False):
    suffix = "-serial" if serial else ""
    lines = (folder / f"{model}{suffix}.jsonl").read_bytes().splitlines()
    meta = json.loads(lines[0])
    if meta["study"] != fingerprint() or meta["model"] != MODELS[model]:
        raise ValueError("incorrect study or weights")
    if len(meta["choices"]) != 5 or len(set(meta["choices"])) != 5:
        raise ValueError("incorrect candidate tokens")
    schedule = spot_checks(model) if serial else ((k, t) for _, k, t in prompts(model))
    rows = {}
    for line, (key, texts) in zip(lines[1:], schedule, strict=True):
        if key in rows:
            raise ValueError("duplicate group")
        rows[key] = checked(json.loads(line), key, len(texts))
    return meta, rows


def primary_sensitivity(folder, meta, grids):
    lines = (folder / "q17-primary.jsonl").read_bytes().splitlines()
    if json.loads(lines[0]) != meta:
        raise ValueError("incorrect primary environment")
    serial_rows = []
    counts = Counter()
    for trial, line, (key, texts) in zip(trials("new"), lines[1:], primary_checks(), strict=True):
        _, scores = checked(json.loads(line), key, len(texts))
        grid = dict(zip(CANONICAL, scores, strict=True))
        serial_rows.append(
            {"expected": trial.expected, "direct": decode_scores(trial.direct, grid)}
        )
        batch = grids[trial.direct.key]
        for cell, row in grid.items():
            counts["n"] += 1
            counts["matches"] += winner(batch[cell]) == winner(row)
        if trial.expected != SUPPORTED:
            # Can changing the tie break alone erase a flip? Require at least
            # one unambiguous approval and one unambiguous non-approval.
            for name, source in [("batch", batch), ("serial", grid)]:
                sure_yes = sure_no = False
                for m, shift in CANONICAL:
                    vals = source[m, shift][:5]
                    approval = vals.pop((-m) % 5)
                    sure_yes |= approval > max(vals)
                    sure_no |= approval < max(vals)
                counts[name + "_tie_robust"] += sure_yes and sure_no
    return {
        **counts,
        "ineligible": partition(serial_rows, False),
        "eligible": partition(serial_rows, True),
    }


def load_model(folder, model):
    meta, rows = archive(folder, model)
    check_meta, serial = archive(folder, model, True)
    if meta != check_meta:
        raise ValueError("different serial environment")
    comparisons = []
    for key, (length, scores) in serial.items():
        if rows[key][0] != length:
            raise ValueError("different token length")
        comparisons.extend(zip(rows[key][1], scores, strict=True))
    audit = {
        "serial_total": len(comparisons),
        "serial_matches": sum(winner(a) == winner(b) for a, b in comparisons),
        "max_logit_delta": max(abs(a[j] - b[j]) for a, b in comparisons for j in range(5)),
    }
    grids = {}
    for task, key, _ in prompts(model):
        grids[task.key] = dict(zip(cells(task), rows[key][1], strict=True))
    if model == "q17":
        audit["extra"] = primary_sensitivity(folder, meta, grids)
    if model != "smol":
        prev = "0.6B" if model == "q06" else "1.7B"
        ref = json.loads((study.ROOT / f"results-{prev}.json").read_bytes())["predictions"]
        for name, m in study.ORDERS.items():
            earlier = {row[0]: row[1] for row in ref[name]}
            counts = defaultdict(Counter)
            for orig, rotated in zip(trials("original"), study.schedule(name)[1], strict=True):
                for a, b in zip(
                    [orig.direct, *orig.extraction],
                    [rotated.direct, *rotated.extraction],
                    strict=True,
                ):
                    counts[a.arm]["total"] += 1
                    counts[a.arm]["matches"] += (
                        LETTERS[winner(grids[a.key][m, 0])] == earlier[b.key]
                    )
            audit[name] = dict(counts)
    return grids, audit


def metrics(pairs):
    return {
        "n": len(pairs),
        "correct": sum(y == v for y, v in pairs),
        "covered": sum(v in study.VERDICTS for _, v in pairs),
        "abstained": sum(v == "abstain" for _, v in pairs),
        "invalid": sum(v == "invalid" for _, v in pairs),
        "eligible": sum(y == SUPPORTED for y, _ in pairs),
        "true_approvals": sum(y == v == SUPPORTED for y, v in pairs),
        "false_approvals": sum(v == SUPPORTED != y for y, v in pairs),
    }


def contrasts(grid):
    """Count all ten pairs in each of five matched blocks along each axis."""

    def different(groups):
        return sum(
            grid[a] != grid[b] for group in groups for a, b in itertools.combinations(group, 2)
        )

    return {
        "relabel": different([[(m, s) for s in range(5)] for m in range(5)]),
        "move_pairs": different([[((k + s) % 5, s) for s in range(5)] for k in range(5)]),
    }


def partition(records, eligible):
    subset = [r for r in records if (r["expected"] == SUPPORTED) == eligible]
    totals = Counter(sum(r["direct"][c] == SUPPORTED for c in CANONICAL) for r in subset)
    return {
        "never": totals[0],
        "sometimes": sum(totals[i] for i in (1, 2, 3, 4)),
        "always": totals[5],
    }


def bootstrap(records):
    groups = defaultdict(list)
    for r in records:
        if r["expected"] != SUPPORTED:
            groups[r["policy"]].append(0 < sum(r["direct"][c] == SUPPORTED for c in CANONICAL) < 5)
    if list(map(len, groups.values())) != [15, 15, 15]:
        raise ValueError("unexpected policy balance")
    rng = random.Random(20261224)
    draws = sorted(sum(sum(rng.choices(g, k=15)) for g in groups.values()) for _ in range(10000))
    return [draws[math.floor(q * (len(draws) - 1))] for q in (0.025, 0.975)]


def record(trial, grids):
    direct = decode_scores(trial.direct, grids[trial.direct.key])
    reports = [decode_scores(t, grids[t.key]) for t in trial.extraction]
    structured = {}
    conventional_results = {}
    for scheme in SCHEMES:
        args = (trial.policy, trial.reports, [x[scheme] for x in reports], trial.goal)
        structured[scheme] = replay(*args)
        conventional_results[scheme] = conventional(*args)
    return {
        "case": trial.name,
        "policy": trial.policy.name,
        "expected": trial.expected,
        "direct": direct,
        "structured": structured,
        "conventional": conventional_results,
    }


def controls():
    fixed_letter = {(m, s): (*study.VERDICTS, "abstain")[(3 - s + m) % 5] for m, s in DIRECT}
    fixed_row = {(m, s): (*study.VERDICTS, "abstain")[(3 + m) % 5] for m, s in DIRECT}
    return {
        "letter_D": fixed_letter,
        "fourth_row": fixed_row,
        "always_supported": dict.fromkeys(DIRECT, SUPPORTED),
        "always_conflict": dict.fromkeys(DIRECT, "conflict"),
    }


def flatten(rows, model, corpus):
    for policy in ["all", *sorted({r["policy"] for r in rows})]:
        group = [r for r in rows if policy in ("all", r["policy"])]
        for arm in controls() if model == "control" else ("direct", "structured", "conventional"):
            for cell in group[0][arm]:
                m, s = cell if cell != AGGREGATE else ("pooled", "")
                yield {
                    "model": model,
                    "corpus": corpus,
                    "policy": policy,
                    "arm": arm,
                    "meaning_shift": m,
                    "letter_shift": s,
                    **metrics([(r["expected"], r[arm][cell]) for r in group]),
                }


def diagnostics(tasks, grids):
    samples = [row for task in tasks for row in grids[task.key].values()]
    return {
        "n": len(samples),
        "letters": Counter(LETTERS[winner(x)] for x in samples),
        "ties": sum(x[:5].count(max(x[:5])) > 1 for x in samples),
        "free_first_in_menu": sum(x[-1] for x in samples),
    }


def summarize(records, tasks, grids):
    checks = []
    for r in records:
        for cell in SCHEMES:
            if r["structured"][cell] != r["conventional"][cell]:
                checks.append([r["case"], cell])
    axes = {}
    for arm in ["direct", *controls()]:
        totals = Counter()
        for r in records:
            totals.update(contrasts(r["direct"] if arm == "direct" else controls()[arm]))
        axes[arm] = dict(totals, pairs=50 * len(records))
    aggregation = {}
    for arm in ("direct", "structured"):
        before, after = [
            metrics([(r["expected"], r[arm][cell]) for r in records])
            for cell in ((0, 0), AGGREGATE)
        ]
        favorable = (
            after["false_approvals"] < before["false_approvals"]
            and after["true_approvals"] >= before["true_approvals"]
        )
        aggregation[arm] = {"favorable": favorable, "original": before, "pooled": after}
    return {
        "ineligible": partition(records, False),
        "eligible": partition(records, True),
        "paired_disagreements": axes,
        "direct": diagnostics([t.direct for t in tasks], grids),
        "extract": diagnostics([q for t in tasks for q in t.extraction], grids),
        "checker_disagreements": checks,
        "aggregation": aggregation,
    }


def outcomes(rows, model, corpus):
    for r in rows:
        yield {
            "model": model,
            "corpus": corpus,
            **{k: r[k] for k in ("case", "policy", "expected")},
            **{
                arm + "_" + (str(cell[0]) + str(cell[1]) if cell != AGGREGATE else cell): value
                for arm in ("direct", "structured", "conventional")
                for cell, value in r[arm].items()
            },
        }


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(folder, output):
    result = {}
    layouts = []
    cases = []
    for model in MODELS:
        grids, audit = load_model(folder, model)
        result[model] = {"audit": audit}
        for corpus in CORPORA:
            tasks = trials(corpus)
            rows = [record(t, grids) for t in tasks]
            result[model][corpus] = summarize(rows, tasks, grids)
            if model == "q17" and corpus == "new":
                result[model][corpus]["bootstrap_count_interval"] = bootstrap(rows)
            cases.extend(outcomes(rows, model, corpus))
            layouts.extend(flatten(rows, model, corpus))
            if model == "q06":
                layouts.extend(flatten([dict(r, **controls()) for r in rows], "control", corpus))
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "layouts.csv", layouts)
    write_csv(output / "cases.csv", cases)
    (output / "summary.json").write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, default=ROOT / "raw")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.archives, args.out)["q17"]["new"]["ineligible"]))
