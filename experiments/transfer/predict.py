"""Run local, pinned MLX checkpoints. stdout contains only synthetic trial predictions."""

import argparse
import hashlib
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from .study import LETTERS, MODELS, ORDERS, fingerprint, schedule

FILES = (
    "config.json",
    "merges.txt",
    "model.safetensors",
    "model.safetensors.index.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
)


def verify_assets(directory, model):
    hashes = {}
    for name in FILES:
        with (directory / name).open("rb") as fh:
            hashes[name] = hashlib.file_digest(fh, "sha256").hexdigest()
    if hashlib.sha256(canonical(hashes).encode()).hexdigest() != MODELS[model]["assets"]:
        raise ValueError("checkpoint or tokenizer differs from the pinned assets")


def measure(tasks, classify):
    """Store predictions in the schedule's exact order, keyed by the full prompt hash."""
    rows = []
    for key, task in tasks.items():
        start = perf_counter_ns()
        answer, tokens = classify(task.text)
        micros = (perf_counter_ns() - start) // 1000
        rows.append([key, answer, tokens, micros])
    return rows


def predict(model, directory):
    os.environ["HF_HUB_OFFLINE"] = "1"
    verify_assets(directory, model)
    schedules = {order: schedule(order)[0] for order in ORDERS}

    import mlx.core as mx
    from mlx_lm import load

    net, tokenizer = load(str(directory.resolve()))
    tokens = [tokenizer.encode(" " + ch, add_special_tokens=False) for ch in LETTERS]
    if any(len(ids) != 1 for ids in tokens) or len({ids[0] for ids in tokens}) != len(LETTERS):
        raise ValueError("expected five distinct one-token choices")
    choices = mx.array([ids[0] for ids in tokens])

    def classify(text):
        ids = tokenizer.encode(text, add_special_tokens=False)
        logits = net(mx.array([ids]))[0, -1]
        # Reading a scalar synchronizes the lazy MLX computation.
        return LETTERS[mx.argmax(logits[choices]).item()], len(ids)

    classify("Warmup. Pick a letter between A and E. Answer:")
    results = {}
    for order, tasks in schedules.items():
        print(f"{model} {order}: {len(tasks)} requests", file=sys.stderr, flush=True)
        results[order] = measure(tasks, classify)
    return {
        "study": fingerprint(),
        "model": MODELS[model],
        "packages": {key: version(key) for key in ("mlx", "mlx-lm", "transformers")},
        "predictions": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path, help="local snapshot directory")
    args = parser.parse_args()
    result = predict(args.model, args.directory)
    # One record per line keeps the archive diffable without duplicating prompts.
    print("{")
    for key in ("study", "model", "packages"):
        print(f'  "{key}": {canonical(result[key])},')
    print('  "predictions": {')
    groups = []
    for order, rows in result["predictions"].items():
        lines = ",\n".join("      " + json.dumps(row) for row in rows)
        groups.append(f'    "{order}": [\n{lines}\n    ]')
    print(",\n".join(groups))
    print("  }\n}")


if __name__ == "__main__":
    main()
