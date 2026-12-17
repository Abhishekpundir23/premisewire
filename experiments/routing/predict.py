"""Run the locked synthetic comparison using a local checkpoint, without a network."""

import argparse
import json
import os
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from ..transfer.predict import verify_assets
from .study import BUDGET, LETTERS, MODELS, PACKAGES, fingerprint, schedule


def _encode(tokenizer, tasks):
    def encode(text):
        return tokenizer.encode(text, add_special_tokens=False)

    letters = [encode(" " + letter) for letter in LETTERS]
    if any(len(v) != 1 for v in letters) or len({v[0] for v in letters}) != len(LETTERS):
        raise ValueError("expected seven distinct single-token options")
    totals = Counter()
    inputs = []
    for task in tasks:
        ids = encode(task.text)
        k = task.question.key, task.arm
        totals[k] += len(ids)
        if not ids or totals[k] > BUDGET:
            raise ValueError("empty input or per-review token budget exceeded")
        inputs.append(ids)
    return [v[0] for v in letters], inputs


def predict(model, directory):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    versions = {name: version(name) for name in PACKAGES}
    if versions != PACKAGES or sys.version_info[:2] != (3, 12):
        raise ValueError("expected the pinned packages and Python 3.12")
    verify_assets(directory, model)
    study = fingerprint()
    tasks = schedule()
    import mlx.core as mx
    from mlx_lm import load

    network, tokenizer = load(str(directory.resolve()))
    tokens, inputs = _encode(tokenizer, tasks)
    choices = mx.array(tokens)
    indices = {token: i for i, token in enumerate(tokens)}

    def measure(ids):
        start = perf_counter_ns()
        logits = network(mx.array([ids]))[0, -1]
        restricted = logits[choices].astype(mx.float32)
        top = mx.argmax(logits)
        mx.eval(restricted, top)
        us = (perf_counter_ns() - start) // 1000
        scores = [round(v * 1_000_000) for v in restricted.tolist()]
        return scores, us, indices.get(top.item(), -1)

    measure(tokenizer.encode("Pick a letter between A and G. Answer:", add_special_tokens=False))
    rows = []
    for i, (task, ids) in enumerate(zip(tasks, inputs, strict=True), 1):
        scores, us, top = measure(ids)
        rows.append([task.key, scores, len(ids), us, top])
        if i % 112 == 0:
            print(f"{model} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    if study != fingerprint():
        raise ValueError("study changed during inference")
    return dict(study=study, model=MODELS[model], packages=versions, predictions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = predict(args.model, args.directory)
    print("{")
    for name in ("study", "model", "packages"):
        print(f'  "{name}": {canonical(result[name])},')
    print('  "predictions": [')
    print(",\n".join("    " + json.dumps(row) for row in result["predictions"]))
    print("  ]\n}")
