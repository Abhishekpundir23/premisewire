"""Serial, offline next-token ranking. Keep the output file local."""

import argparse
import os
import struct
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical

from ..journal.schedules import require
from ..menu_order.run import verify
from .language import LETTERS, MODELS, ORDERS, PACKAGES, fingerprint, render, stamp, trials


def metadata(model, frozen):
    return dict(
        study=frozen,
        model=MODELS[model],
        packages=PACKAGES,
        choices=[330, 389, 340, 422, 414] if model == "smol" else [362, 425, 356, 422, 468],
    )


def run(model, path, frozen):
    os.environ["HF_HUB_OFFLINE"] = "1"
    require(fingerprint() == frozen, "study changed")
    require(all(version(p) == v for p, v in PACKAGES.items()), "unexpected package version")
    verify(model, path)
    import mlx.core as mx
    from mlx_lm import load

    mx.set_cache_limit(512 * 1024**2)
    net, tokenizer = load(str(path.resolve()))
    head = net.model.embed_tokens.as_linear if net.args.tie_word_embeddings else net.lm_head
    meta = metadata(model, frozen)
    choices = meta["choices"]

    def encode(text):
        return tokenizer.encode(text, add_special_tokens=False)

    require([encode(" " + x) for x in LETTERS] == [[c] for c in choices], "unexpected tokenizer")
    candidates = mx.array(choices)

    def rank(text):
        start = perf_counter_ns()
        tokens = encode(text)
        logits = head(net.model(mx.array([tokens]))[:, -1, :])[0]
        scores = logits[candidates].astype(mx.float32)
        free = mx.argmax(logits)
        mx.eval(scores, free)
        micros = (perf_counter_ns() - start) // 1000
        return [
            stamp(text),
            len(tokens),
            micros,
            struct.pack(">5f", *scores.tolist()).hex(),
            free.item() in choices,
        ]

    rank("Which is a fruit? A = plum B = pen C = key D = hat E = cup\nAnswer:")
    rows = []
    for i, trial in enumerate(trials(), 1):
        rows.extend(rank(render(trial, r, model)) for r in ORDERS)
        if i % 10 == 0:
            print(f"{model} {i} conversations", file=sys.stderr, flush=True)
    require(frozen == fingerprint(), "study changed during run")
    return dict(meta=meta, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(canonical(run(args.model, args.directory, args.fingerprint)))
