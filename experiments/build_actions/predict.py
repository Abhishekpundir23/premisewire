"""Run the frozen schedule once on a verified local MLX checkpoint."""

import argparse
import os
import sys
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from ..journal.schedules import require
from ..retelling.predict import check
from .language import MODELS, OUTPUT_LIMIT, PACKAGES, PROMPT_LIMIT, fingerprint, schedule


def predict(name, directory, expected):
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check(directory, name)
    tasks = schedule()
    require(fingerprint(tasks) == expected, "study changed before generation")
    from mlx_lm import load, stream_generate

    model, tokenizer = load(str(directory.resolve()))

    def generate(prompt):
        ids = tokenizer.encode(prompt, add_special_tokens=False)
        require(1 <= len(ids) <= PROMPT_LIMIT, "unexpected prompt length")
        start = perf_counter_ns()
        chunks = list(stream_generate(model, tokenizer, prompt=ids, max_tokens=OUTPUT_LIMIT))
        elapsed = perf_counter_ns() - start
        last = chunks[-1]
        require(last.prompt_tokens == len(ids), "unexpected prompt token count")
        return [
            "".join(c.text for c in chunks),
            len(ids),
            last.generation_tokens,
            last.finish_reason,
            elapsed,
        ]

    generate("Count to three.")
    rows = []
    for i, task in enumerate(sorted(tasks, key=lambda t: t.key), 1):
        rows.append([task.key, *generate(task.text)])
        if i % 40 == 0:
            print(f"{name} {i}/{len(tasks)}", file=sys.stderr, flush=True)
    require(fingerprint(schedule()) == expected, "study changed during generation")
    return dict(
        checkpoint=name, model=MODELS[name], packages=PACKAGES, study=expected, predictions=rows
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(canonical(predict(args.name, args.directory, args.fingerprint)))
