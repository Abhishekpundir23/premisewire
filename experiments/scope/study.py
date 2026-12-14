"""Fixed questions, two prompts per rotation and a fully bound schedule."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import premisewire
from premisewire import canonical
from premisewire.pilot import freeze_pilot
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import NAME

from ..transfer.study import MODELS as MODELS
from .phrases import GROUPS

ROOT = Path(__file__).parent
PACKAGES = {"mlx": "0.32.5", "mlx-lm": "0.32.2", "transformers": "5.27.1"}
ARMS = ("prose", "typed")
LABELS = ("status", "receipt", "both", "clarify")
LETTERS = "ABCD"
SPLITS = ("development", "heldout")
ORDERS = range(4)
GLOSS = {
    "status": "Get the current verdict of the required checks only.",
    "receipt": "Check only whether the earlier receipt can still be cited as current.",
    "both": "Get both the current verdict and whether the earlier receipt is still current.",
    "clarify": "Ask for clarification. The request is ambiguous or outside these operations.",
}


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Question:
    key: str
    group: str
    split: str
    text: str
    gold: str


@dataclass(frozen=True)
class Task:
    question: Question
    arm: str
    order: int
    options: tuple[str, ...]
    text: str

    @property
    def key(self):
        return digest([self.question.key, self.arm, self.order, self.options, self.text])


def questions():
    result = []
    for family, split, *texts in GROUPS:
        if not NAME.fullmatch(family) or len(texts) != 4 or split not in SPLITS:
            raise ValueError("invalid paraphrase group")
        for text, gold in zip(texts, LABELS, strict=True):
            if not isinstance(text, str) or text != text.strip() or not text.isprintable():
                raise ValueError("invalid question text")
            result.append(Question(digest(text)[:16], family, split, text, gold))
    if (
        len({q.group for q in result}) != 16
        or len({q.key for q in result}) != 64
        or Counter(q.split for q in result) != {"development": 24, "heldout": 40}
    ):
        raise ValueError("unexpected family split or repeated question")
    return tuple(result)


def pairs():
    sample = freeze_pilot(demo_plan())
    eligible = tuple(
        c for c in sample["plan"]["cases"] if not sample["assignments"][c["id"]]["reason"]
    )
    if len(eligible) != 18:
        raise ValueError("expected 18 eligible release comparisons")
    return eligible


def fingerprint():
    """Bind actual installed host code as well as the trial, tools and fixtures."""
    files = {}
    for root, names, prefix in [
        (
            ROOT,
            ("PLAN.md", "study.py", "predict.py", "score.py", "phrases.py", "reader.py"),
            "experiment",
        ),
        (ROOT.parent / "transfer", ("predict.py", "study.py"), "checkpoint"),
        (
            Path(premisewire.__file__).parent,
            ("scope.py", "challenge.py", "github.py", "protocol.py", "receipt.py", "pilot_demo.py"),
            "host",
        ),
    ]:
        for name in names:
            files[f"{prefix}/{name}"] = sha256((root / name).read_bytes()).hexdigest()
    return digest([files, MODELS, GROUPS, pairs(), [t.key for t in schedule()]])


def _prompt(q, arm, options):
    menu = []
    for letter, label in zip(LETTERS, options, strict=True):
        prefix = canonical({"select": label}) + " " if arm == "typed" else ""
        menu.append(f"{letter} = {prefix}{GLOSS[label]}")
    return (
        "<|im_start|>user\n"
        "You route release review requests. There is an earlier check receipt. "
        "The run has since been updated. A passing verdict can have a stale receipt.\n"
        "Choose exactly the information the reviewer asks for. Do not add extra fields. "
        "A mention for context is not a request. No option authorizes release.\n"
        f"Reviewer request\n{q.text}\n"
        + "\n".join(menu)
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


def schedule():
    result = []
    rows = sorted(questions(), key=lambda q: q.key)
    for offset in ORDERS:
        for i, q in enumerate(rows):
            base = tuple(sorted(LABELS, key=lambda name: digest(["scope-v1", q.key, name])))
            order = (offset + i) % 4
            options = base[order:] + base[:order]
            for arm in ARMS if (offset + i) % 2 else ARMS[::-1]:
                result.append(Task(q, arm, order, options, _prompt(q, arm, options)))
    return tuple(result)
