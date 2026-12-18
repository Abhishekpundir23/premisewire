"""One offline, synchronized next-token classification per distinct prompt."""

import argparse
import os
import sys
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from ..retelling.predict import check
from .study import LETTERS, MAX_PROMPT, MODELS, PACKAGES, design


def encode(tokenizer, prompts):
    choices = [tokenizer.encode(" " + c, add_special_tokens=False) for c in LETTERS]
    if any(len(t) != 1 for t in choices) or len({t[0] for t in choices}) != len(LETTERS):
        raise ValueError("expected three separate one-token choices")
    encoded = {
        key: tokenizer.encode(text, add_special_tokens=False) for key, text in prompts.items()
    }
    if any(not 1 <= len(ids) <= MAX_PROMPT for ids in encoded.values()):
        raise ValueError("unexpected prompt length")
    return [t[0] for t in choices], encoded


def predict(model, directory):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    check(directory, model)
    fingerprint, _, _, prompts = design()
    import mlx.core as mx
    from mlx_lm import load

    network, tokenizer = load(str(directory.resolve()))
    tokens, encoded = encode(tokenizer, prompts)
    choices = mx.array(tokens)

    def classify(ids):
        start = perf_counter_ns()
        logits = network(mx.array([ids]))[0, -1][choices].astype(mx.float32).tolist()
        elapsed = (perf_counter_ns() - start) // 1000
        return [round(v * 1_000_000) for v in logits], len(ids), elapsed

    classify(tokenizer.encode("Pick one of A, B, or C. Answer:", add_special_tokens=False))
    rows = []
    for i, (key, ids) in enumerate(encoded.items(), 1):
        rows.append([key, *classify(ids)])
        if i % 64 == 0 or i == len(encoded):
            print(f"{model} {i}/{len(encoded)}", file=sys.stderr, flush=True)
    if fingerprint != design()[0]:
        raise ValueError("study changed during measurement")
    return dict(study=fingerprint, model=MODELS[model], packages=PACKAGES, predictions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(canonical(predict(args.model, args.directory)))
