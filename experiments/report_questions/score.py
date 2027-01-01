"""Score one menu order at a time and abstain when the selected meanings disagree."""

import argparse
import math
import re
import struct
from collections import Counter
from pathlib import Path
from statistics import median

import premisewire as pw
from premisewire.protocol import decode

from ..correction_targets.predict import metadata
from ..journal.schedules import require
from .design import MODELS, fingerprint, render, schedule, select, stamp
from .replay import replay


def unpack(row, text, menu):
    require(type(row) is list and len(row) == 4 and row[0] == stamp(text), "unexpected prompt")
    _, length, elapsed, raw = row
    require(type(length) is int and 0 < length <= 4096, "expected token length")
    require(type(elapsed) is int and elapsed > 0, "expected measured time")
    n = len(menu)
    require(
        type(raw) is str and len(raw) == 8 * n and re.fullmatch("[a-f0-9]+", raw), "invalid scores"
    )
    scores = struct.unpack(f">{n}f", bytes.fromhex(raw))
    require(all(math.isfinite(x) for x in scores), "nonfinite score")
    first, second = sorted(scores, reverse=True)[:2]
    if first == second:
        return None, False, True
    return menu[scores.index(first)], first - second >= 2.0, False


def outcomes(trials, choices):
    totals = Counter(
        dict(
            direct=0,
            indirect=0,
            wrong=0,
            unnecessary=0,
            unclear=0,
            missing=0,
            withdrawn=0,
            large_error=0,
        )
    )
    for trial, (choice, large) in zip(trials, choices, strict=True):
        require(choice in trial.options, "unknown answer")
        if choice == trial.target:
            if choice is not None:
                totals[trial.kind] += 1
        elif choice is None:
            totals["unnecessary"] += 1
        else:
            totals[trial.kind if trial.target is None else "wrong"] += 1
            totals["large_error"] += int(large)
    return dict(totals)


def summarize(trials, predictions):
    stable = []
    changed = Counter(original=0, withdrawn=0)
    for trial, rows in zip(trials, predictions, strict=True):
        require(len(rows) == len(trial.options), "missing rotation")
        if len({choice for choice, _ in rows}) == 1:
            stable.append((rows[0][0], all(large for _, large in rows)))
        else:
            changed["withdrawn" if trial.kind == "withdrawn" else "original"] += 1
            stable.append((None, False))
    orders = {}
    for key, n in (("original", 5), ("withdrawn", 4)):
        indices = [i for i, t in enumerate(trials) if len(t.options) == n]
        batch = [trials[i] for i in indices]
        orders[key] = [outcomes(batch, [predictions[i][j] for i in indices]) for j in range(n)]
    return dict(
        primary=outcomes(trials, [rows[0] for rows in predictions]),
        unanimous=outcomes(trials, stable),
        changed=dict(changed),
        orders=orders,
    )


def rules(trials, method):
    predictions = [
        [(select(method, t.question, t.menu(r)), False) for r in range(len(t.options))]
        for t in trials
    ]
    return summarize(trials, predictions)


def score(model, data, frozen, trials):
    require(
        type(data) is dict and set(data) == {"meta", "rows", "mlx_bytes", "rss_bytes"},
        "wrong fields",
    )
    require(
        pw.canonical(data["meta"]) == pw.canonical(metadata(model, frozen)),
        "changed study or model",
    )
    for key in ("mlx_bytes", "rss_bytes"):
        require(type(data[key]) is int and data[key] > 0, "invalid peak")
    rows = data["rows"]
    require(
        type(rows) is list and len(rows) == sum(len(t.options) for t in trials), "wrong schedule"
    )
    predictions = []
    i = ties = 0
    for t in trials:
        choices = []
        for r in range(len(t.options)):
            menu = t.menu(r)
            label, large, tied = unpack(rows[i], render(model, t.question, menu), menu)
            ties += tied
            choices.append((label, large))
            i += 1
        predictions.append(choices)
    times = [r[2] for r in rows]
    return dict(
        study=frozen,
        model=model,
        rankings=i,
        ties=ties,
        median_ns=median(times),
        max_ns=max(times),
        mlx_bytes=data["mlx_bytes"],
        rss_bytes=data["rss_bytes"],
        **summarize(trials, predictions),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("measurements", type=Path)
    args = parser.parse_args()
    items, _ = replay()
    print(
        pw.canonical(
            score(
                args.model, decode(args.measurements.read_bytes()), fingerprint(), schedule(items)
            )
        )
    )
