"""Score the final name or decline, including any second question."""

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


def metric(cases, outcomes):
    totals = dict(
        direct=0,
        indirect=0,
        wrong=0,
        unnecessary=0,
        unclear=0,
        missing=0,
        withdrawn=0,
        expanded=0,
        words=0,
        lines=0,
    )
    for c, (answer, first, expanded) in zip(cases, outcomes, strict=True):
        totals["words"] += first.words + expanded * c.full.words
        totals["lines"] += first.lines + expanded * c.full.lines
        totals["expanded"] += expanded
        if answer == c.target:
            if answer is not None:
                totals[c.kind] += 1
        elif answer is None:
            totals["unnecessary"] += 1
        else:
            totals[c.kind if c.target is None else "wrong"] += 1
    return totals


def script(cases, *, inspect=False):
    rows = []
    for case in cases:
        short = case.focus
        more = short.more and (inspect if case.target is None else case.target not in short.labels)
        available = case.full.labels if more else short.labels
        require(case.target is None or case.target in available, "target unreachable")
        rows.append((case.target, short, more))
    return metric(cases, rows)


def answer(case, first, reverse, choices):
    selection = choices[Job(case.question, first, reverse)]
    expanded = selection == MORE
    if expanded:
        require(first.more, "unexpected expansion")
        selection = choices[Job(case.question, case.full, reverse)]
    require(
        selection is None or selection in (case.full if expanded else first).labels,
        "unexpected choice",
    )
    return selection, first, expanded


def compare(cases, choices):
    results = {}
    previous = {}
    for reverse in (False, True):
        record = {}
        errors = {}
        for key in ("full", "focus"):
            rows = [answer(c, getattr(c, key), reverse, choices) for c in cases]
            record[key] = metric(cases, rows)
            final = [row[0] for row in rows]
            errors[key] = {
                i
                for i, (c, name) in enumerate(zip(cases, final, strict=True))
                if name is not None and name != c.target
            }
            if reverse:
                record[key]["changed"] = sum(
                    a != b for a, b in zip(previous[key], final, strict=True)
                )
            previous[key] = final
        record["new_errors"] = len(errors["focus"] - errors["full"])
        record["avoided_errors"] = len(errors["full"] - errors["focus"])
        results["reversed" if reverse else "primary"] = record
    return results


def rule(cases, method):
    choices = {}
    for job in schedule(cases):
        selected = select(method, job.question, job.screen.labels)
        choices[job] = MORE if selected is None and job.screen.more else selected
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
        options = [key for key, _ in job.choices()]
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
