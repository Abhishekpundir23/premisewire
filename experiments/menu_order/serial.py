"""Recheck the first direct and report questions per new policy without a shared prefix."""

import argparse
import os
from importlib.metadata import version
from pathlib import Path

from premisewire import canonical

from .design import CANONICAL, LETTERS, MODELS, cells, digest, fingerprint, render, trials
from .run import verify


def spot_checks(model):
    seen = set()
    for trial in trials("new"):
        if trial.policy.name in seen:
            continue
        seen.add(trial.policy.name)
        for task in (trial.direct, trial.extraction[0]):
            texts = [render(task, cell, model) for cell in cells(task)]
            yield digest(canonical(texts).encode()), texts


def primary_checks():
    """Additional numerical sensitivity check after inspecting the planned probes."""
    for trial in trials("new"):
        texts = [render(trial.direct, cell, "q17") for cell in CANONICAL]
        yield digest(canonical(texts).encode()), texts


def run(model, directory, primary=False):
    os.environ["HF_HUB_OFFLINE"] = "1"
    verify(model, directory)
    import mlx.core as mx
    from mlx_lm import load

    mx.set_cache_limit(512 * 1024**2)
    net, tokenizer = load(str(directory.resolve()))

    def encode(text):
        return tokenizer.encode(text, add_special_tokens=False)

    tokens = [encode(" " + letter) for letter in LETTERS]
    if any(len(t) != 1 for t in tokens) or len({t[0] for t in tokens}) != 5:
        raise ValueError("expected five distinct one-token answers")
    candidates = [t[0] for t in tokens]
    meta = {
        "study": fingerprint(),
        "model": MODELS[model],
        "packages": {p: version(p) for p in ("mlx", "mlx-lm", "transformers", "tokenizers")},
        "choices": candidates,
    }
    print(canonical(meta), flush=True)
    choices = mx.array(candidates)
    for key, texts in primary_checks() if primary else spot_checks(model):
        ids = [encode(text) for text in texts]
        if len({len(row) for row in ids}) != 1:
            raise ValueError("expected equal-length menu variants")
        scores = []
        for row in ids:
            logits = net(mx.array([row]))[0, -1]
            values = logits[choices].astype(mx.float32)
            free = mx.argmax(logits)
            mx.eval(values, free)
            scores.append(values.tolist() + [free.item() in candidates])
        print(canonical([key, len(ids[0]), scores]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--primary", action="store_true", help="Extra Qwen3 1.7B check of all primary decisions"
    )
    args = parser.parse_args()
    if args.primary and args.model != "q17":
        parser.error("the extra primary check is for q17 only")
    run(args.model, args.directory, args.primary)
