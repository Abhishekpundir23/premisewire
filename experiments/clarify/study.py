"""Pair follow-up prompts by conversation, answer meaning and letter placement."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import premisewire
from premisewire.clarify import ANCHORS, MODES
from premisewire.protocol import NAME

from ..scope.study import LABELS, LETTERS, MODELS, Task, digest, pairs
from ..scope.study import fingerprint as prior_fingerprint
from .corpus import GROUPS

ROOT = Path(__file__).parent
BUDGET = 1152
STOPS = ("cancelled", "unsupported", "unclear", "conflict")
WORDS = {
    "status": "the current verdict of the required checks",
    "receipt": "whether the earlier receipt is still current evidence",
}
GLOSS = {
    "status": "Only the current verdict of the required checks.",
    "receipt": "Only whether the earlier receipt is still current evidence.",
    "both": "Both the current verdict and whether the earlier receipt is current evidence.",
    "clarify": "No read. The request was cancelled, unsupported, unclear or contradictory.",
}


@dataclass(frozen=True)
class Conversation:
    key: str
    group: str
    split: str
    anchor: str
    opening: str
    reply: str
    kind: str
    gold: str


def other(anchor):
    return "status" if anchor == "receipt" else "receipt"


def command(mode, anchor, label):
    if mode == "direct":
        return label
    return {anchor: "keep", other(anchor): "switch", "both": "add", "clarify": "clarify"}[label]


def questions():
    rows = []
    texts = set()
    for i, (group, anchor, opening, keep, add, switch, stop, last) in enumerate(GROUPS):
        if not NAME.fullmatch(group) or anchor not in ANCHORS or stop not in STOPS:
            raise ValueError("invalid conversation family")
        for text in (opening, keep, add, switch, last):
            if (
                not text
                or text != text.strip()
                or not text.isprintable()
                or len(text.encode()) > 148
                or text in texts
            ):
                raise ValueError("invalid or repeated conversation text")
            texts.add(text)
        for kind, reply, gold in [
            ("keep", keep, anchor),
            ("add", add, "both"),
            ("switch", switch, other(anchor)),
            (stop, last, "clarify"),
        ]:
            key = digest([opening, reply])[:16]
            rows.append(
                Conversation(
                    key,
                    group,
                    "development" if i < 4 else "heldout",
                    anchor,
                    opening,
                    reply,
                    kind,
                    gold,
                )
            )
    if len(GROUPS) != 16 or len({q.group for q in rows}) != 16 or len({q.key for q in rows}) != 64:
        raise ValueError("expected 16 distinct families of four")
    for part, n in [(rows[:16], 4), (rows[16:], 12)]:
        if Counter(r.gold for r in part) != dict.fromkeys(LABELS, n) or Counter(
            r.kind for r in part if r.gold == "clarify"
        ) != dict.fromkeys(STOPS, n // 4):
            raise ValueError("unbalanced conversation labels")
    return tuple(rows)


def followup(mode, anchor):
    if mode == "direct":
        return "Which information about the checks do you want now?"
    return (
        f"You chose {WORDS[anchor]}. Should I also check {WORDS[other(anchor)]}? "
        "You can change your selection."
    )


def _prompt(q, mode, labels):
    options = "\n".join(
        f"{letter} = {command(mode, q.anchor, label)}. {GLOSS[label]}"
        for letter, label in zip(LETTERS, labels, strict=True)
    )
    return (
        "<|im_start|>user\n"
        "You route release review requests. Required checks have run again. "
        "A passing verdict can have a stale receipt. Interpret the latest reply in context. "
        "A correction replaces the earlier choice. Do not add extra fields. "
        "No option authorizes release.\n"
        f"Reviewer: {q.opening}\n"
        f"Initial field: {q.anchor}\n"
        f"Assistant: {followup(mode, q.anchor)}\n"
        f"Reviewer: {q.reply}\n"
        f"{options}\n"
        "Answer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


def trials(q):
    base = tuple(sorted(LABELS, key=lambda k: digest(["clarify-v1", q.key, k])))
    for i in range(4):
        labels = base[i:] + base[:i]
        for mode in MODES:
            yield Task(q, mode, i, labels, _prompt(q, mode, labels))


def schedule():
    return tuple(sorted((t for q in questions() for t in trials(q)), key=lambda t: t.key))


def fixture():
    case = next(c for c in pairs() if c["id"] == "run-02-2")
    a, b = case["before"], case["after"]
    if b["status"] != "supported" or a["receipt"] == b["receipt"]:
        raise ValueError("expected passing checks with expired earlier proof")
    return case


def fingerprint():
    files = {}
    for directory, names in [
        (ROOT, ("PLAN.md", "corpus.py", "study.py", "predict.py", "score.py")),
        (ROOT.parent / "intent", ("score.py",)),
        (Path(premisewire.__file__).parent, ("clarify.py", "scope_confirm.py")),
    ]:
        for name in names:
            files[directory.name + "/" + name] = sha256((directory / name).read_bytes()).hexdigest()
    return digest(
        [prior_fingerprint(), files, GROUPS, MODELS, fixture(), [t.key for t in schedule()]]
    )
