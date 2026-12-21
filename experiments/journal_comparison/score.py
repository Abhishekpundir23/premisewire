"""Score the original generated outputs, including invalid or truncated answers."""

import argparse
from collections import Counter
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from ..journal.schedules import require
from .language import (
    LABELS,
    MODELS,
    OUTPUT_LIMIT,
    PACKAGES,
    PROMPT_LIMIT,
    VIEWS,
    fingerprint,
    schedule,
)


def read(record, tasks):
    require(
        type(record) is dict
        and set(record) == {"study", "checkpoint", "model", "packages", "predictions"},
        "unexpected fields",
    )
    name = record["checkpoint"]
    require(
        type(name) is str
        and name in MODELS
        and record["model"] == MODELS[name]
        and record["packages"] == PACKAGES,
        "wrong checkpoint or runtime",
    )
    require(record["study"] == fingerprint(tasks), "different study")
    rows = record["predictions"]
    require(type(rows) is list, "expected a list")
    result = {}
    for key, row in zip(sorted({t.key for t in tasks}), rows, strict=True):
        require(type(row) is list and len(row) == 5 and row[0] == key, "wrong presentation")
        _, text, tokens, count, reason = row
        require(
            type(text) is str
            and len(text.encode()) <= 8192
            and type(tokens) is int
            and 1 <= tokens <= PROMPT_LIMIT
            and type(count) is int
            and 1 <= count <= OUTPUT_LIMIT
            and (reason == "stop" or (reason == "length" and count == OUTPUT_LIMIT)),
            "invalid generation",
        )
        label = text.strip().casefold()
        result[key] = (label if reason == "stop" and label in LABELS else "invalid", tokens, count)
    return result


def score(record):
    tasks = schedule()
    answers = read(record, tasks)
    views = {}
    for view in VIEWS:
        totals = Counter()
        pairs = Counter()
        prompts = set()
        labels = Counter()
        for task in tasks:
            if task.view != view:
                continue
            prompts.add(task.key)
            answer, tokens, count = answers[task.key]
            labels[answer] += 1
            hit = answer == task.gold
            pairs[task.case] += hit
            totals[task.question + "_correct"] += hit
            totals.update(
                total=1,
                correct=hit,
                invalid=answer == "invalid",
                split=task.split,
                split_correct=task.split and hit,
                false_match=task.gold == "different" and answer == "same",
                false_alarm=task.gold == "same" and answer == "different",
                overconfident=task.gold == "uncertain" and answer in ("same", "different"),
                input_tokens=tokens,
                output_tokens=count,
            )
        views[view] = dict(
            **totals,
            labels=dict(labels),
            unique=len(prompts),
            perfect=sum(n == 6 for n in pairs.values()),
        )
    return dict(
        checkpoint=record["checkpoint"], study=record["study"], prompts=len(answers), views=views
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(canonical(score(decode(args.archive.read_bytes()))))
