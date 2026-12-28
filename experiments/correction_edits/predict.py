"""Run local serial rankings against previously verified model files."""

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
from .cases import cases, render, schedule
from .design import MODELS, PACKAGES, fingerprint, metadata, stamp
from .replay import replay


def run(model, directory, frozen):
    os.environ["HF_HUB_OFFLINE"] = "1"
    require(fingerprint() == frozen, "study changed")
    require(all(version(p) == v for p, v in PACKAGES.items()), "unexpected package version")
    verify(model, directory)
    histories = cases()
    checked = replay(histories)
    import mlx.core as mx
    from mlx_lm import load

    mx.set_cache_limit(512 * 1024**2)
    net, tokenizer = load(str(directory.resolve()))
    head = net.model.embed_tokens.as_linear if net.args.tie_word_embeddings else net.lm_head
    meta = metadata(model, frozen)
    ids = meta["choices"]

    def encode(text):
        return tokenizer.encode(text, add_special_tokens=False)

    require([encode(" " + c) for c in "ABCD"] == [[i] for i in ids], "unexpected tokenizer")
    candidates = mx.array(ids)

    def rank(text):
        start = perf_counter_ns()
        tokens = encode(text)
        logits = head(net.model(mx.array([tokens]))[:, -1, :])[0]
        scores = logits[candidates].astype(mx.float32)
        free = mx.argmax(logits)
        mx.eval(scores, free)
        elapsed = (perf_counter_ns() - start) // 1000
        return [
            stamp(text),
            len(tokens),
            elapsed,
            struct.pack(">4f", *scores.tolist()).hex(),
            free.item() in ids,
        ]

    rank("Which is a fruit? A = plum B = pen C = key D = hat\nAnswer:")
    rows = []
    for i, r, arm in schedule():
        rows.append(rank(render(histories[i], r, arm, model, checked[i])))
        if len(rows) % 192 == 0:
            print(f"{model} {len(rows)} ranks", file=sys.stderr, flush=True)
    require(fingerprint() == frozen, "study changed during run")
    return dict(meta=meta, rows=rows, peak_bytes=mx.get_peak_memory())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(canonical(run(args.model, args.directory, args.fingerprint)))
