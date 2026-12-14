"""Run a complete offline Qwen3 trial. Only synthetic measurements go to stdout."""

import argparse
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path

from premisewire import canonical

from ..scope.study import LETTERS, MODELS, PACKAGES
from ..transfer.predict import verify_assets
from .study import BUDGET, fingerprint, schedule


def predict(model, directory):
    os.environ["HF_HUB_OFFLINE"] = "1"
    versions = {k: version(k) for k in PACKAGES}
    if versions != PACKAGES or sys.version_info[:2] != (3, 12):
        raise ValueError("expected the pinned packages and Python 3.12")
    verify_assets(directory, model)
    study = fingerprint()
    tasks = schedule()
    import mlx.core as mx
    from mlx_lm import load

    network, tokenizer = load(str(directory.resolve()))
    tokens = [tokenizer.encode(" " + letter, add_special_tokens=False) for letter in LETTERS]
    if any(len(t) != 1 for t in tokens) or len({t[0] for t in tokens}) != len(tokens):
        raise ValueError("expected four distinct single tokens")
    choices = mx.array([t[0] for t in tokens])

    def measure(text, width=4):
        ids = tokenizer.encode(text, add_special_tokens=False)
        scores = network(mx.array([ids]))[0, -1][choices[:width]].astype(mx.float32).tolist()
        return [round(v * 1_000_000) for v in scores], len(ids)

    measure("Warmup. Pick a letter between A and D. Answer:")
    predictions = []
    consumed = {}
    for i, task in enumerate(tasks, 1):
        scores, tokens = measure(task.text, len(task.options))
        key = (task.question.key, task.arm == "menu")
        consumed[key] = consumed.get(key, 0) + tokens
        if consumed[key] > BUDGET:
            raise ValueError("per-request input token budget exceeded")
        predictions.append([task.key, scores, tokens])
        if i % 64 == 0:
            print(f"{model} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    if study != fingerprint():
        raise ValueError("study changed during inference")
    return dict(study=study, model=MODELS[model], packages=versions, predictions=predictions)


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
