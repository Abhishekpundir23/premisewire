"""Rank the frozen visible labels using an already verified, local MLX checkpoint."""

import argparse
import os
import resource
import struct
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

import premisewire as pw

from ..journal.schedules import require
from ..menu_order.run import verify
from .design import LETTERS, MODELS, PACKAGES, fingerprint, metadata, schedule, stamp
from .replay import replay


def run(model, path, frozen):
    os.environ["HF_HUB_OFFLINE"] = "1"
    require(fingerprint() == frozen, "study changed")
    require(sys.platform == "darwin", "measure process RSS in bytes on macOS")
    require(all(version(k) == v for k, v in PACKAGES.items()), "unexpected runtime")
    verify(model, path)
    questions, _ = replay()
    import mlx.core as mx
    from mlx_lm import load

    mx.set_cache_limit(512 * 1024**2)
    net, tok = load(str(path.resolve()))
    head = net.model.embed_tokens.as_linear if net.args.tie_word_embeddings else net.lm_head
    meta = metadata(model, frozen)
    ids = meta["choices"]

    def encode(text):
        return tok.encode(text, add_special_tokens=False)

    require([encode(" " + c) for c in LETTERS] == [[i] for i in ids], "unexpected tokenizer")
    jobs = schedule(questions)
    groups = {job.letters() for job in jobs} | {"ABCDE"}
    candidates = {key: mx.array([ids[LETTERS.index(c)] for c in key]) for key in groups}

    def rank(text, letters):
        start = perf_counter_ns()
        tokens = encode(text)
        logits = head(net.model(mx.array([tokens]))[:, -1, :])[0]
        scores = logits[candidates[letters]].astype(mx.float32)
        mx.eval(scores)
        elapsed = perf_counter_ns() - start
        return [
            stamp(text),
            len(tokens),
            elapsed,
            struct.pack(f">{len(letters)}f", *scores.tolist()).hex(),
        ]

    rank("Which is a fruit? A = plum B = key C = hat D = pen E = cup\nAnswer:", "ABCDE")
    rows = []
    for job in jobs:
        rows.append(rank(job.render(model), job.letters()))
        if len(rows) % 100 == 0:
            print(f"{len(rows)} rankings", file=sys.stderr, flush=True)
    require(fingerprint() == frozen, "study changed during execution")
    return dict(
        meta=meta,
        rows=rows,
        mlx_bytes=mx.get_peak_memory(),
        rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(pw.canonical(run(args.model, args.directory, args.fingerprint)))
