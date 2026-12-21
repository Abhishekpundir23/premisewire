"""One unconstrained greedy completion per unique prompt on a local checkpoint."""

import argparse
import os
from pathlib import Path

from premisewire import canonical

from ..journal.schedules import require
from ..retelling.predict import check
from .language import MODELS, OUTPUT_LIMIT, PACKAGES, PROMPT_LIMIT, fingerprint, schedule


def predict(name, directory, expected):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check(directory, name)
    tasks = schedule()
    require(fingerprint(tasks) == expected, "study changed before generation")
    from mlx_lm import load, stream_generate

    model, tokenizer = load(str(directory.resolve()))
    prompts = {t.key: t.text for t in tasks}
    rows = []
    for key in sorted(prompts):
        ids = tokenizer.encode(prompts[key], add_special_tokens=False)
        require(1 <= len(ids) <= PROMPT_LIMIT, "unexpected prompt length")
        chunks = []
        for item in stream_generate(model, tokenizer, prompt=ids, max_tokens=OUTPUT_LIMIT):
            chunks.append(item.text)
        require(item.prompt_tokens == len(ids), "token count changed")
        rows.append([key, "".join(chunks), len(ids), item.generation_tokens, item.finish_reason])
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
