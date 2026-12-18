"""Validate a complete local classification archive and score paired histories."""

import argparse
from pathlib import Path
from statistics import median

from premisewire import canonical
from premisewire.protocol import MAX_PACKET, decode

from .study import ARMS, MAX_PROMPT, MODELS, ORDERS, PACKAGES, QUESTIONS, design


def _validate(data, fingerprint, prompts):
    fields = {"study", "model", "packages", "predictions"}
    if type(data) is not dict or set(data) != fields:
        raise ValueError("expected one complete classification archive")
    model = next((k for k, v in MODELS.items() if v == data["model"]), None)
    if model is None or data["packages"] != PACKAGES or data["study"] != fingerprint:
        raise ValueError("unknown model, dependencies or study")
    rows = data["predictions"]
    if type(rows) is not list or len(rows) != len(prompts):
        raise ValueError("missing or extra predictions")
    scores = {}
    for row, (key, text) in zip(rows, prompts.items(), strict=True):
        if type(row) is not list or len(row) != 4 or row[0] != key:
            raise ValueError("predictions must follow the exact unique prompt schedule")
        _, logits, tokens, elapsed = row
        if (
            type(logits) is not list
            or len(logits) != 3
            or any(type(x) is not int or abs(x) > 10**12 for x in logits)
            or type(tokens) is not int
            or not 1 <= tokens <= min(MAX_PROMPT, len(text.encode()))
            or type(elapsed) is not int
            or not 1 <= elapsed <= 10**9
        ):
            raise ValueError("invalid classification record")
        best = max(logits)
        scores[key] = (logits.index(best) if logits.count(best) == 1 else None, tokens, elapsed)
    return model, scores


def _question(records, answers, arm, question, tasks, scores):
    choices = [answers[r.key][arm][question] for r in records]
    rows = [
        (r.truth[question], answer)
        for r, pair in zip(records, choices, strict=True)
        for answer in pair
    ]
    recovered = [
        a
        for r, pair in zip(records, choices, strict=True)
        if r.scenario.startswith("recovered")
        for a in pair
    ]
    values = [scores[t.key] for t in tasks]
    return dict(
        n=len(records),
        robust=sum(
            pair == [r.truth[question]] * 2 for r, pair in zip(records, choices, strict=True)
        ),
        correct=sum(a == gold for gold, a in rows),
        flips=sum(a != b for a, b in choices),
        false_yes=sum(a == "yes" != gold for gold, a in rows),
        false_no=sum(a == "no" != gold for gold, a in rows),
        unnecessary=sum(a == "no" and gold == "yes" for gold, a in rows),
        withheld=sum(a != "yes" and gold == "yes" for gold, a in rows),
        abstain=sum(a == "unknown" for gold, a in rows),
        unknown_correct=sum(a == gold == "unknown" for gold, a in rows),
        missed=sum(a != "no" for a in recovered) if question == "continuous" else 0,
        unsafe=sum(a == "yes" for a in recovered) if question == "continuous" else 0,
        ties=sum(choice is None for choice, _, _ in values),
        tokens=sum(tokens for _, tokens, _ in values),
        median_us=int(median(elapsed for _, _, elapsed in values)),
    )


def _pair_hits(records, answers, arm):
    grouped = {(r.block, r.scenario): answers[r.key][arm]["continuous"] for r in records}
    return {
        (block, slot)
        for block in {r.block for r in records}
        for slot in range(1, 5)
        if grouped[block, f"steady{slot}"] == ["yes", "yes"]
        and grouped[block, f"recovered{slot}"] == ["no", "no"]
    }


def score(archive, *, details=False):
    fingerprint, records, tasks, prompts = design()
    model, scores = _validate(archive, fingerprint, prompts)
    authorized = [r for r in records if r.grant == "both"]
    answers = {r.key: {a: {q: [] for q in QUESTIONS} for a in ARMS} for r in authorized}
    for task in tasks:
        choice = scores[task.key][0]
        pair = answers[task.case][task.arm][task.question]
        if len(pair) != task.order:
            raise ValueError("unexpected answer order")
        pair.append(ORDERS[task.order][choice] if choice is not None else "unknown")
    report = dict(
        study=fingerprint, model=model, unique=len(prompts), summary={}, pairs={}, paired={}
    )
    for split in ("dev", "test"):
        group = [r for r in authorized if r.split == split]
        keys = {r.key for r in group}
        subset = [t for t in tasks if t.case in keys]
        report["summary"][split] = {
            arm: {
                q: _question(
                    group,
                    answers,
                    arm,
                    q,
                    [t for t in subset if t.arm == arm and t.question == q],
                    scores,
                )
                for q in QUESTIONS
            }
            for arm in ARMS
        }
        hits = {a: _pair_hits(group, answers, a) for a in ARMS}
        report["pairs"][split] = {a: len(rows) for a, rows in hits.items()}
        n = 4 * len({r.block for r in group})
        events = hits["events"]
        report["paired"][split] = {
            a: dict(
                only_events=len(events - other),
                only_other=len(other - events),
                both=len(events & other),
                neither=n - len(events | other),
            )
            for a, other in hits.items()
            if a != "events"
        }
    if details:
        report.update(answers=answers, archive=archive)
    return report


def validate_report(report):
    if type(report) is not dict or "archive" not in report:
        raise ValueError("expected a detailed report")
    if canonical(report) != canonical(score(report["archive"], details=True)):
        raise ValueError("report does not agree with classification archive")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    with args.archive.open("rb") as source:
        print(canonical(score(decode(source.read(MAX_PACKET + 1)), details=args.details)))
