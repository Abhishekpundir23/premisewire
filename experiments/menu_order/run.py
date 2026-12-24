"""Run the frozen grid offline on Apple Silicon. No sampling or generation."""

import argparse
import hashlib
import os
import sys
from importlib.metadata import version
from pathlib import Path

from premisewire import canonical

from ..transfer.predict import FILES
from .design import LETTERS, MODELS, digest, fingerprint, prompts


def verify(model, path):
    names = set(FILES)
    if model == "smol":
        names.add("special_tokens_map.json")
    if {p.name for p in path.iterdir()} != names:
        raise ValueError(f"expected only the pinned files: {sorted(names)}")
    hashes = {}
    for name in names:
        with (path / name).open("rb") as f:
            hashes[name] = hashlib.file_digest(f, "sha256").hexdigest()
    if digest(canonical(hashes).encode()) != MODELS[model]["assets"]:
        raise ValueError("checkpoint assets changed")


def evaluate(net, ids, candidates):
    """Share an exact prefix within one question, then fork independent suffixes."""
    import mlx.core as mx
    from mlx_lm.models.cache import ConcatenateKVCache

    if len({len(x) for x in ids}) != 1:
        raise ValueError("expected equal-length menu variants")
    n = next(i for i, col in enumerate(zip(*ids, strict=True)) if len(set(col)) != 1)
    if n == 0:
        raise ValueError("no shared prefix")
    cache = [ConcatenateKVCache() for _ in net.layers]
    net.model(mx.array([ids[0][:n]]), cache=cache)
    for layer in cache:
        layer.state = tuple(mx.broadcast_to(v, (len(ids), *v.shape[1:])) for v in layer.state)
    hidden = net.model(mx.array([x[n:] for x in ids]), cache=cache)[:, -1, :]
    head = net.model.embed_tokens.as_linear if net.args.tie_word_embeddings else net.lm_head
    logits = head(hidden)
    scores = logits[:, mx.array(candidates)].astype(mx.float32)
    free = mx.argmax(logits, axis=1)
    mx.eval(scores, free)
    return [
        row + [token in candidates]
        for row, token in zip(scores.tolist(), free.tolist(), strict=True)
    ]


def run(model, directory):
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
    for i, (_, key, texts) in enumerate(prompts(model), 1):
        ids = [encode(t) for t in texts]
        scores = evaluate(net, ids, candidates)
        print(canonical([key, len(ids[0]), scores]), flush=True)
        if i % 20 == 0:
            print(f"{model} {i} prompt groups", file=sys.stderr, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run(args.model, args.directory)
