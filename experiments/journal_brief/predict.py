"""One local forward pass per presentation. Never execute an answer."""

import argparse
import os
from pathlib import Path

from premisewire import canonical

from ..journal.schedules import require
from ..retelling.predict import check
from .language import LETTERS, MODELS, PACKAGES, fingerprint, schedule


def predict(model, directory, expected):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    check(directory, model)
    tasks = schedule()
    require(fingerprint(tasks) == expected, "study changed before inference")

    import mlx.core as mx
    from mlx_lm import load

    network, tokenizer = load(str(directory.resolve()))
    tokens = [tokenizer.encode(k, add_special_tokens=False) for k in LETTERS]
    require(
        all(len(t) == 1 for t in tokens) and len({t[0] for t in tokens}) == 6,
        "expected six one-token answer labels",
    )
    choices = mx.array([t[0] for t in tokens])
    predictions = []
    for task in tasks:
        ids = tokenizer.encode(task.text, add_special_tokens=False)
        require(1 <= len(ids) <= 1024, "unexpected prompt length")
        scores = network(mx.array([ids]))[0, -1, choices].tolist()
        require(all(abs(score) < float("inf") for score in scores), "invalid letter scores")
        winner = max(range(6), key=scores.__getitem__)
        predictions.append([task.key, LETTERS[winner], len(ids)])
    require(fingerprint(schedule()) == expected, "study changed during inference")
    return dict(
        checkpoint=model,
        model=MODELS[model],
        packages=PACKAGES,
        study=expected,
        predictions=predictions,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(canonical(predict(args.model, args.directory, args.fingerprint)))
