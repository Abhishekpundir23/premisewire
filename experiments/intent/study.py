"""A balanced, label-blind schedule. All primary outcomes use one vote per request."""

from hashlib import sha256
from pathlib import Path

import premisewire
from premisewire.intent import QUESTIONS
from premisewire.protocol import NAME

from ..scope.study import (
    LABELS,
    MODELS,
    Question,
    Task,
    _prompt,
    digest,
)
from ..scope.study import fingerprint as scope_fingerprint
from ..scope.study import (
    questions as previous_questions,
)
from .corpus import GROUPS

ROOT = Path(__file__).parent
BUDGET = 1152
PROMPTS = {
    "status": "Does the reviewer ask for the current verdict of the required checks?",
    "receipt": "Does the reviewer ask whether the earlier receipt can still be cited as current?",
    "clarify": (
        "Is the request ambiguous or outside the two available operations "
        "(current verdict and whether the earlier receipt is current)?"
    ),
}


def questions():
    result = []
    for i, (family, *texts) in enumerate(GROUPS):
        if not NAME.fullmatch(family):
            raise ValueError("invalid family")
        split = "development" if i < 4 else "heldout"
        for gold, text in zip(LABELS, texts, strict=True):
            if (
                not text.strip()
                or text != text.strip()
                or not text.isprintable()
                or len(text.encode()) > 190
            ):
                raise ValueError("expected one short printable request")
            result.append(Question(digest(text)[:16], family, split, text, gold))
    keys = {q.key for q in result}
    if (
        len(result) != 64
        or len(keys) != 64
        or len({q.group for q in result}) != 16
        or keys.intersection(q.key for q in previous_questions())
    ):
        raise ValueError("expected 16 fresh groups of four distinct questions")
    return tuple(result)


def binary(q, field, options):
    return (
        "<|im_start|>user\n"
        "You route release review requests. There is an earlier check receipt. "
        "The run has since been updated. A passing verdict can have a stale receipt.\n"
        "Choose exactly the information the reviewer asks for. Do not add extra fields. "
        "A mention for context is not a request. No option authorizes release.\n"
        f"Reviewer request\n{q.text}\n"
        f"{PROMPTS[field]}\nA = {options[0]}\nB = {options[1]}\n"
        "Answer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


def trials(q):
    menu = tuple(sorted(LABELS, key=lambda x: digest(["scope-v1", q.key, x])))
    for i in range(4):
        labels = menu[i:] + menu[:i]
        yield Task(q, "menu", i, labels, _prompt(q, "typed", labels))
    for field in QUESTIONS:
        for i, labels in enumerate((("yes", "no"), ("no", "yes"))):
            yield Task(q, field, i, labels, binary(q, field, labels))


def schedule():
    tasks = [task for q in questions() for task in trials(q)]
    return tuple(sorted(tasks, key=lambda t: t.key))


def fingerprint():
    # Pin the previous frozen study, which includes its prompts, rule, host and fixtures.
    files = {}
    for root, names, prefix in [
        (ROOT, ("study.py", "PLAN.md", "predict.py", "score.py", "corpus.py"), "trial"),
        (ROOT.parent / "scope", ("score.py",), "reference"),
        (Path(premisewire.__file__).parent, ("intent.py", "scope_confirm.py"), "host"),
    ]:
        for name in names:
            files[f"{prefix}/{name}"] = sha256((root / name).read_bytes()).hexdigest()
    return digest([files, scope_fingerprint(), GROUPS, MODELS, [t.key for t in schedule()]])
