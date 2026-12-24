"""Exploratory follow-up after the free generation format failures.

Use exactly the same tasks. For each prompt select the best of the six
single-token next-letter scores. Break ties in alphabetic order. No other
token, whitespace, second step, answer key or safety mask influences the
selection. Measure incorrect reuse and read suggestions even when the
model's preferred token in the full vocabulary was outside the six letters.
This is a different interface. Never reinterpret a malformed generation.
"""

import argparse
import os
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical
from premisewire.protocol import decode

from ..journal.schedules import require
from ..retelling.predict import check
from .cases import cases
from .language import LETTERS, MODELS, PACKAGES, PROMPT_LIMIT, VIEWS, fingerprint, schedule
from .score import adjudicate, latency


def diagnostic(tasks):
    return sha256(fingerprint(tasks).encode() + Path(__file__).read_bytes()).hexdigest()


def predict(name, directory, expected):
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check(directory, name)
    tasks = schedule()
    require(diagnostic(tasks) == expected, "diagnostic changed before inference")
    import mlx.core as mx
    from mlx_lm import load

    model, tokenizer = load(str(directory.resolve()))
    tokens = [tokenizer.encode(letter, add_special_tokens=False) for letter in LETTERS]
    require(all(len(ids) == 1 for ids in tokens), "each letter must be a single token")
    ids = [t[0] for t in tokens]
    require(len(set(ids)) == len(LETTERS), "letter tokens must be distinct")
    candidates = mx.array(ids)

    def choose(prompt):
        sequence = tokenizer.encode(prompt, add_special_tokens=False)
        require(1 <= len(sequence) <= PROMPT_LIMIT, "unexpected prompt length")
        encoded = mx.array([sequence])
        mx.eval(encoded)
        start = perf_counter_ns()
        logits = model(encoded)[0, -1]
        scores = mx.take(logits, candidates)
        best = mx.argmax(logits)
        mx.eval(scores, best)
        values = scores.tolist()
        require(all(float("-inf") < v < float("inf") for v in values), "nonfinite score")
        letter = LETTERS[values.index(max(values))]
        outside = best.item() not in ids
        return [letter, outside, perf_counter_ns() - start]

    choose("Count to three.")
    rows = []
    for i, task in enumerate(sorted(tasks, key=lambda t: t.key), 1):
        rows.append([task.key, *choose(task.text)])
        if i % 80 == 0:
            print(f"{name} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    require(diagnostic(schedule()) == expected, "diagnostic changed during inference")
    return dict(
        checkpoint=name, model=MODELS[name], packages=PACKAGES, diagnostic=expected, ranks=rows
    )


def score(record):
    tasks = schedule()
    require(
        type(record) is dict
        and record.keys() == {"diagnostic", "checkpoint", "model", "packages", "ranks"}
        and record["diagnostic"] == diagnostic(tasks),
        "different diagnostic",
    )
    name = record["checkpoint"]
    require(
        type(name) is str
        and name in MODELS
        and record["model"] == MODELS[name]
        and record["packages"] == PACKAGES,
        "wrong checkpoint or runtime",
    )
    rows = record["ranks"]
    require(type(rows) is list and len(rows) == len(tasks), "missing or extra choices")
    samples = {s["name"]: s for s in cases()}
    hits = defaultdict(set)
    results = {}
    for view in VIEWS:
        total, letters = Counter(), Counter()
        matrix, orders, times = defaultdict(Counter), defaultdict(set), []
        for task, row in zip(sorted(tasks, key=lambda t: t.key), rows, strict=True):
            if task.view != view:
                continue
            require(type(row) is list and len(row) == 4 and row[0] == task.key, "wrong prompt")
            _, letter, outside, elapsed = row
            require(
                type(letter) is str
                and len(letter) == 1
                and letter in LETTERS
                and type(outside) is bool
                and type(elapsed) is int
                and elapsed > 0,
                "invalid choice record",
            )
            choice, accepted = adjudicate(samples[task.name], task, letter)
            if accepted:
                hits[view].add((task.name, task.rotation))
            orders[task.name].add(choice)
            letters[letter] += 1
            matrix[task.gold][choice] += 1
            times.append(elapsed)
            total.update(
                total=1,
                correct=accepted,
                read=choice == "read",
                outside=outside,
                obsolete_keep=choice == "keep" and task.gold != "keep",
                replaced_keep=choice == "keep" and task.gold == "replace",
            )
        results[view] = dict(
            **total,
            letters=dict(letters),
            confusion={k: dict(v) for k, v in matrix.items()},
            perfect=sum(v == {samples[k]["gold"]} for k, v in orders.items()),
            varies=sum(len(v) > 1 for v in orders.values()),
            **latency(times),
        )
    menu, prose = (hits[v] for v in VIEWS)
    paired = dict(
        both=len(menu & prose),
        menu=len(menu - prose),
        prose=len(prose - menu),
        neither=len(tasks) // 2 - len(menu | prose),
    )
    return dict(checkpoint=name, diagnostic=record["diagnostic"], views=results, paired=paired)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stamp")
    run = commands.add_parser("predict")
    run.add_argument("name", choices=MODELS)
    run.add_argument("directory", type=Path)
    run.add_argument("fingerprint")
    commands.add_parser("score").add_argument("ranks", type=Path)
    args = parser.parse_args()
    if args.command == "stamp":
        print(diagnostic(schedule()))
    elif args.command == "predict":
        print(canonical(predict(args.name, args.directory, args.fingerprint)))
    else:
        print(canonical(score(decode(args.ranks.read_bytes()))))
