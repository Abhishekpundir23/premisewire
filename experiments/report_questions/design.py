"""Freeze local menu order, model inputs and deterministic selectors."""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random

import premisewire as pw

from ..correction_panel.study import fingerprint as panel
from ..correction_targets.language import LETTERS, MODELS, PACKAGES, stamp
from ..journal.schedules import require

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Trial:
    kind: str
    question: str
    options: tuple[str | None, ...]
    target: str | None

    def menu(self, rotation):
        return self.options[rotation:] + self.options[:rotation]


def schedule(questions):
    rng = Random(90001)
    trials = []
    for kind, q, labels, target, remaining in questions:
        names = [*labels, None]
        rng.shuffle(names)
        trials.append(Trial(kind, q, tuple(names), target))
        if remaining is not None:
            names.remove(target)
            require(set(names) == set(remaining) | {None}, "wrong reduced menu")
            trials.append(Trial("withdrawn", q, tuple(names), None))
    Random(90002).shuffle(trials)
    return trials


def render(model, question, menu):
    choices = [
        f"{letter} = {label or 'Ask for clarification'}"
        for letter, label in zip(LETTERS[: len(menu)], menu, strict=True)
    ]
    system = (
        "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
        if model == "smol"
        else ""
    )
    start = "" if model == "smol" else "<think>\n\n</think>\n\n"
    return (
        system + "<|im_start|>user\nWhich export report is this person asking about? "
        "Select a report only if exactly one matches. If it is missing or ambiguous, "
        "choose Ask for clarification.\nQuestion: "
        + question
        + "\n"
        + "\n".join(choices)
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n"
        + start
        + "Answer:"
    )


def _terms(text):
    return re.findall("[a-z0-9]+", text.lower())


def select(method, question, menu):
    if method == "ask":
        return None
    require(method in ("exact", "overlap"), "unknown rule")
    words = _terms(question)
    scores = {}
    for label in menu:
        if label is None:
            continue
        name = _terms(label)
        if method == "exact":
            scores[label] = int(any(words[i : i + len(name)] == name for i in range(len(words))))
        else:
            scores[label] = len(set(words) & set(name))
    best = max(scores.values())
    hits = [key for key, value in scores.items() if value == best]
    return hits[0] if best and len(hits) == 1 else None


def fingerprint():
    files = [
        HERE / name
        for name in (
            "PLAN.md",
            "cases.json",
            "design.py",
            "replay.py",
            "peer.mjs",
            "predict.py",
            "score.py",
            "__main__.py",
            "../menu_order/run.py",
            "../correction_targets/predict.py",
            "../correction_targets/language.py",
            "../../examples/report_menu_demo.py",
            "../../integrations/node/report-menu.mjs",
        )
    ]
    files.append(Path(pw.__file__).with_name("report_menu.py"))
    return stamp(
        [panel(), MODELS, PACKAGES, LETTERS, [sha256(f.read_bytes()).hexdigest() for f in files]]
    )
