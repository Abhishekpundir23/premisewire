"""Collect one local run. Emit only the synthetic prediction archive on stdout."""

import argparse
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from ..transfer.predict import verify_assets
from .study import LETTERS, MODELS, PACKAGES, fingerprint, questions, schedule


def measure(tasks, classify):
    rows = []
    for i, task in enumerate(tasks, 1):
        start = perf_counter_ns()
        scores, length = classify(task.text)
        micros = (perf_counter_ns() - start) // 1000
        # Fixed-point values keep the archive portable under our integer JSON rules.
        rows.append([task.key, [round(v * 1_000_000) for v in scores], length, micros])
        if i % 120 == 0:
            print(f"Completed {i}/{len(tasks)} requests", file=sys.stderr, flush=True)
    return rows


def predict(model, directory):
    os.environ["HF_HUB_OFFLINE"] = "1"
    versions = {key: version(key) for key in PACKAGES}
    if versions != PACKAGES or sys.version_info[:2] != (3, 12):
        raise ValueError("expected Python 3.12 and the study package versions")
    verify_assets(directory, model)
    study = fingerprint()
    qs = questions()
    tasks = schedule(qs)

    import mlx.core as mx
    from mlx_lm import load

    network, tokenizer = load(str(directory.resolve()))
    tokens = [tokenizer.encode(" " + letter, add_special_tokens=False) for letter in LETTERS]
    if any(len(ids) != 1 for ids in tokens) or len({ids[0] for ids in tokens}) != len(LETTERS):
        raise ValueError("each choice must be one distinct token")
    choices = mx.array([ids[0] for ids in tokens])

    def classify(text):
        ids = tokenizer.encode(text, add_special_tokens=False)
        logits = network(mx.array([ids]))[0, -1]
        return logits[choices].astype(mx.float32).tolist(), len(ids)

    classify("Warmup. Pick a letter between A and F. Answer:")
    rows = measure(tasks, classify)
    if study != fingerprint():
        raise ValueError("study changed during inference")
    return {
        "study": study,
        "model": MODELS[model],
        "packages": versions,
        "host_us": {q.key: q.host_us for q in qs},
        "predictions": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = predict(args.model, args.directory)
    print("{")
    for key in ("study", "model", "packages", "host_us"):
        print(f'  "{key}": {canonical(result[key])},')
    print('  "predictions": [')
    print(",\n".join("    " + json.dumps(row) for row in result["predictions"]))
    print("  ]\n}")


if __name__ == "__main__":
    main()
