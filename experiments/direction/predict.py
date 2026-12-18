"""Run unedited one-word proposals through one pinned local MLX checkpoint."""

import argparse
import os
import sys
from pathlib import Path

from premisewire import canonical

from ..retelling.predict import check as check
from .corpus import cases
from .study import MAX_OUTPUT, MAX_PROMPT, MODELS, PACKAGES, fingerprint, schedule


def encode(tokenizer, tasks):
    data = [tokenizer.encode(t.text, add_special_tokens=False) for t in tasks]
    if any(not 1 <= len(ids) <= MAX_PROMPT for ids in data):
        raise ValueError("unexpected direction prompt length")
    return data


def predict(model, directory):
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
        segments = []
        for step in stream_generate(network, tokenizer, prompt=ids, max_tokens=MAX_OUTPUT):
            segments.append(step.text)
        if step.prompt_tokens != len(ids):
            raise ValueError("prompt length changed")
        return ["".join(segments), len(ids), step.generation_tokens, step.finish_reason]

    generate(tokenizer.encode("Count to three.", add_special_tokens=False))
    predictions = []
    for i, (task, ids) in enumerate(zip(tasks, prompts, strict=True), 1):
        predictions.append([task.key, *generate(ids)])
        if i % 32 == 0:
            print(f"{model} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    if study != fingerprint(cases()):
        raise ValueError("study changed during inference")
    return dict(study=study, model=MODELS[model], packages=PACKAGES, predictions=predictions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(canonical(predict(args.model, args.directory)))
