"""Generate unedited responses from one local checkpoint. No network or retry."""

import argparse
import os
import sys
from importlib.metadata import version
from pathlib import Path

from premisewire import canonical

from ..transfer.predict import verify_assets
from .corpus import cases
from .study import MAX_OUTPUT, MAX_PROMPT, MODELS, PACKAGES, fingerprint, schedule


def check(directory, model):
    if sys.version_info[:2] != (3, 12) or {k: version(k) for k in PACKAGES} != PACKAGES:
        raise ValueError("use Python 3.12 with the pinned versions")
    if directory.name != MODELS[model]["revision"]:
        raise ValueError("expected the pinned snapshot directory")
    verify_assets(directory, model)


def encode(tokenizer, tasks):
    prompts = [tokenizer.encode(t.text, add_special_tokens=False) for t in tasks]
    if any(not 1 <= len(ids) <= MAX_PROMPT for ids in prompts):
        raise ValueError("unexpected prompt length")
    return prompts


def predict(directory, model):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check(directory, model)
    records = cases()
    study = fingerprint(records)
    tasks = schedule(records)
    from mlx_lm import load, stream_generate

    network, tokenizer = load(str(directory.resolve()))
    prompts = encode(tokenizer, tasks)

    def generate(ids):
        # A new greedy generation with no carried conversation or shared KV cache.
        parts = []
        for result in stream_generate(network, tokenizer, prompt=ids, max_tokens=MAX_OUTPUT):
            parts.append(result.text)
        if len(ids) != result.prompt_tokens:
            raise ValueError("prompt length changed")
        return ["".join(parts), len(ids), result.generation_tokens, result.finish_reason]

    generate(tokenizer.encode("Count to three.", add_special_tokens=False))
    responses = []
    for i, (task, ids) in enumerate(zip(tasks, prompts, strict=True), 1):
        responses.append([task.key, *generate(ids)])
        if i % 16 == 0:
            print(f"{model} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    if fingerprint(cases()) != study:
        raise ValueError("study changed during inference")
    return dict(study=study, model=MODELS[model], packages=PACKAGES, predictions=responses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(canonical(predict(args.directory, args.model)))
