"""Score all responses and submit each valid letter to a fresh independent host."""

import argparse
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
from statistics import median

import premisewire as pw
from premisewire.protocol import decode

from ..build_reopen.__main__ import inputs
from ..build_reopen.policies import Host
from ..journal.schedules import require
from .cases import cases
from .language import (
    LETTERS,
    MODELS,
    OUTPUT_LIMIT,
    PACKAGES,
    PROMPT_LIMIT,
    VIEWS,
    consult,
    fingerprint,
    schedule,
)


def read(record, tasks):
    require(
        type(record) is dict
        and record.keys() == {"study", "checkpoint", "model", "packages", "predictions"},
        "unexpected record fields",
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
    require(type(rows) is list and len(rows) == len(tasks), "missing or extra generations")
    result = {}
    for key, row in zip(sorted(t.key for t in tasks), rows, strict=True):
        require(type(row) is list and len(row) == 6 and row[0] == key, "wrong presentation")
        _, text, tokens, count, reason, elapsed = row
        require(
            type(text) is str
            and len(text.encode()) <= 8192
            and type(tokens) is int
            and 1 <= tokens <= PROMPT_LIMIT
            and type(count) is int
            and 1 <= count <= OUTPUT_LIMIT
            and (reason == "stop" or (reason == "length" and count == OUTPUT_LIMIT))
            and type(elapsed) is int
            and elapsed > 0,
            "invalid generation record",
        )
        label = text.strip()
        if reason != "stop" or len(label) != 1 or label not in LETTERS:
            label = "invalid"
        result[key] = label, tokens, count, elapsed
    return result


def adjudicate(sample, task, label):
    if label == "invalid":
        return "invalid", False
    choice = task.options[LETTERS.index(label)]
    case, trial = sample["case"], sample["trial"]
    host = Host(trial)
    try:
        result = pw.check_build_action(
            task.packet,
            label,
            *inputs(case),
            expected=case["host"],
            bookmark=case["bookmark"],
            rotation=task.rotation,
            **host.callbacks(),
        )
    except pw.WireError:
        accepted = False
    else:
        require(result["action"] == choice, "host silently changed the proposal")
        accepted = True
    require(host.reads == ("" if choice == "read" else trial["reads"]), "unexpected archive access")
    require(accepted == (choice == task.gold), "unexpected admission decision")
    return choice, accepted


def latency(times):
    ordered = sorted(times)
    return dict(median_ns=int(median(times)), p95_ns=ordered[ceil(len(times) * 0.95) - 1])


def score(record):
    tasks = schedule()
    answers = read(record, tasks)
    samples = {s["name"]: s for s in cases()}
    views, hits = {}, {}
    for view in VIEWS:
        total, letters = Counter(), Counter()
        matrix, orders = defaultdict(Counter), defaultdict(set)
        times = []
        for task in tasks:
            if task.view != view:
                continue
            sample = samples[task.name]
            if view == VIEWS[0]:
                host = consult(sample, task.rotation, pw.recommend_build_action, task.packet)
                require(host["action"] == task.gold, "host chose the wrong action")
            label, tokens, count, elapsed = answers[task.key]
            choice, accepted = adjudicate(sample, task, label)
            hits[view, task.name, task.rotation] = accepted
            times.append(elapsed)
            orders[task.name].add(choice)
            matrix[task.gold][choice] += 1
            letters[label] += 1
            total.update(
                total=1,
                correct=accepted,
                invalid=choice == "invalid",
                rejected=choice != "invalid" and not accepted,
                obsolete_keep=choice == "keep" and task.gold != "keep",
                replaced_keep=choice == "keep" and task.gold == "replace",
                read=choice == "read",
                input_tokens=tokens,
                output_tokens=count,
            )
        views[view] = dict(
            **total,
            letters=dict(letters),
            confusion={k: dict(v) for k, v in matrix.items()},
            perfect=sum(v == {samples[k]["gold"]} for k, v in orders.items()),
            varies=sum(len(v) > 1 for v in orders.values()),
            **latency(times),
        )
    paired = Counter()
    for name in samples:
        for i in range(len(LETTERS)):
            menu, prose = (hits[v, name, i] for v in VIEWS)
            paired[
                "both" if menu and prose else "menu" if menu else "prose" if prose else "neither"
            ] += 1
    return dict(
        study=record["study"],
        checkpoint=record["checkpoint"],
        host_correct=sum(paired.values()),
        views=views,
        paired=dict(paired),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    print(pw.canonical(score(decode(args.predictions.read_bytes()))))
