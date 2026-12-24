"""Counterbalance the meaning and letter at each displayed row of the original menu."""

import hashlib
from functools import lru_cache
from itertools import product
from pathlib import Path

from premisewire import canonical
from premisewire.protocol import decode

from ..transfer import study

ROOT = Path(__file__).parent
MODELS = {
    "q06": study.MODELS["0.6B"],
    "q17": study.MODELS["1.7B"],
    "smol": {
        "repo": "mlx-community/SmolLM2-1.7B-Instruct",
        "revision": "464b438b25894353a54836ec5d5a09157e62aa71",
        "assets": "c7fa76bddb563a0cc4cf5147339b960bfd495d2c8f774c5009975125e207e423",
    },
}
CORPORA = {"original": study.ROOT / "cases.json", "new": ROOT / "new.json"}
DIRECT = tuple(product(range(5), repeat=2))
CANONICAL = tuple((m, 0) for m in range(5))
LETTERS = study.LETTERS


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint():
    paths = [ROOT / f for f in ("PLAN.md", "design.py", "run.py", "new.json")]
    paths += [study.ROOT / f for f in ("study.py", "cases.json", "checkers.py")]
    return digest(
        canonical({str(p.relative_to(ROOT.parent)): digest(p.read_bytes()) for p in paths}).encode()
    )


@lru_cache
def trials(corpus):
    return study.compile_cases(decode(CORPORA[corpus].read_bytes()), "primary")[1]


def cells(task):
    return DIRECT if task.arm == "direct" else CANONICAL


def meaning(task, cell, index):
    """Decode an A..E token index with two independent left rotations (meaning, letter)."""
    m, shift = cell
    return task.options[(index - shift + m) % 5]


def render(task, cell, model):
    head, tail = task.text.rsplit("\nA = ", 1)
    tail = tail.split("\nAnswer one letter only.", 1)[1]
    m, shift = cell
    lines = [
        f"{LETTERS[(i + shift) % 5]} = {study._DESCRIPTIONS[task.options[(i + m) % 5]]}"
        for i in range(5)
    ]
    if model == "smol":
        head = (
            "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
            + head
        )
        tail = tail.replace("<think>\n\n</think>\n\n", "")
    return head + "\n" + "\n".join(lines) + "\nAnswer one letter only." + tail


def prompts(model):
    for corpus in CORPORA:
        for t in trials(corpus):
            for task in [t.direct, *t.extraction]:
                texts = [render(task, cell, model) for cell in cells(task)]
                yield task, digest(canonical(texts).encode()), texts
