"""Keep the opening decision fixed when comparing replacement and appended reports."""

import argparse
from pathlib import Path
from statistics import median

import premisewire as pw
from premisewire.protocol import decode

from ..journal.schedules import require
from ..report_questions.design import select
from ..report_questions.score import unpack
from .design import MODELS, MORE, Job, fingerprint, metadata, schedule
from .replay import replay

PATHS = ("full", "replace", "append")


def metric(cases, path, outcomes):
    totals = dict(
        direct=0,
        indirect=0,
        outside=0,
        wrong=0,
        unnecessary=0,
        unclear=0,
        missing=0,
        withdrawn=0,
        expanded=0,
        words=0,
        lines=0,
    )
    for c, (name, expanded) in zip(cases, outcomes, strict=True):
        first = c.full if path == "full" else c.first
        require(not expanded or first.more, "unexpected expansion")
        visible = first.labels
        totals["words"] += first.words
        totals["lines"] += first.lines
        if expanded:
            totals["expanded"] += 1
            if path == "append":
                visible = c.order
                totals["words"] += 2 + sum(len(x.split()) for x in c.extra)
                totals["lines"] += 1 + len(c.extra)
            else:
                visible = c.full.labels
                totals["words"] += c.full.words
                totals["lines"] += c.full.lines
        require(name is None or name in visible, "unavailable choice")
        if name == c.target:
            if name is not None:
                totals[c.kind] += 1
        elif name is None:
            totals["unnecessary"] += 1
        else:
            totals[c.kind if c.target is None else "wrong"] += 1
    return totals


def script(cases, inspect):
    result = {}
    for path in PATHS:
        rows = []
        for c in cases:
            need = inspect if c.target is None else c.target not in c.first.labels
            rows.append((c.target, path != "full" and c.first.more and need))
        result[path] = metric(cases, path, rows)
    return result


def compare(cases, choices):
    result = {}
    previous = {}
    for reverse in (False, True):
        paths = {key: [] for key in PATHS}
        forced = []
        record = {}
        errors = {}
        for c in cases:
            full = choices[Job(c.question, c.full, reverse)]
            short = choices[Job(c.question, c.first, reverse)]
            grown = choices[Job(c.question, c.first, reverse, c.extra)]
            if c.first.more:
                forced.append((c, full, grown))
            paths["full"].append((full, False))
            paths["replace"].append((full, True) if short == MORE else (short, False))
            paths["append"].append((grown, True) if short == MORE else (short, False))
        for path, rows in paths.items():
            record[path] = metric(cases, path, rows)
            final = [name for name, _ in rows]
            errors[path] = {
                i
                for i, (c, name) in enumerate(zip(cases, final, strict=True))
                if name is not None and name != c.target
            }
            if reverse:
                record[path]["changed"] = sum(
                    a != b for a, b in zip(final, previous[path], strict=True)
                )
            previous[path] = final
        record["new_errors"] = len(errors["append"] - errors["replace"])
        record["avoided_errors"] = len(errors["replace"] - errors["append"])
        record["different"] = sum(
            a != b for a, b in zip(paths["replace"], paths["append"], strict=True)
        )
        record["forced"] = dict(
            screens=len(forced),
            different=sum(a != b for _, a, b in forced),
            replace_errors=sum(a is not None and a != c.target for c, a, _ in forced),
            append_errors=sum(b is not None and b != c.target for c, _, b in forced),
            replace_correct=sum(a is not None and a == c.target for c, a, _ in forced),
            append_correct=sum(b is not None and b == c.target for c, _, b in forced),
        )
        result["relabelled" if reverse else "primary"] = record
    return result


def rule(cases, method):
    choices = {}
    for job in schedule(cases):
        name = select(method, job.question, job.names)
        choices[job] = MORE if name is None and job.partial else name
    return compare(cases, choices)


def score(model, data, frozen, cases):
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
    jobs = schedule(cases)
    rows = data["rows"]
    require(type(rows) is list and len(rows) == len(jobs), "wrong schedule")
    predictions = {}
    ties = 0
    for job, row in zip(jobs, rows, strict=True):
        options = job.options()
        choice, _, tie = unpack(row, job.render(model), options)
        predictions[job] = choice
        ties += tie
    times = [r[2] for r in rows]
    return dict(
        study=frozen,
        model=model,
        rankings=len(jobs),
        ties=ties,
        median_ns=median(times),
        max_ns=max(times),
        mlx_bytes=data["mlx_bytes"],
        rss_bytes=data["rss_bytes"],
        **compare(cases, predictions),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("measurements", type=Path)
    args = parser.parse_args()
    cases, _ = replay()
    print(
        pw.canonical(
            score(args.model, decode(args.measurements.read_bytes()), fingerprint(), cases)
        )
    )
