"""Compile the conversations in publication order. Keep intent labels out of the prompt."""

import re
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import premisewire as pw
from premisewire.protocol import _Log, decode

from ..journal.schedules import require
from ..menu_order.design import LETTERS, MODELS
from ..scope.study import PACKAGES as RUNTIME

ROOT = Path(__file__).parent
PACKAGES = {**RUNTIME, "tokenizers": "0.23.3"}
ORDERS = range(5)


def stamp(value):
    return sha256(pw.canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Trial:
    name: str
    family: str
    policy: pw.Policy
    journal: pw.Journal
    writer: str
    request: str
    gold: str | None

    def permission(self):
        return dict(pin=self.journal.pin, writer=self.writer, generation=1)

    def check(self, target):
        return pw.check_correction_target(
            self.journal, self.request, target, writer=self.writer, latest=self.permission
        )

    @property
    def options(self):
        return [e.id for e in self.journal.events if e.kind == "assert"] + [None]

    @property
    def active(self):
        retired = {e.value for e in self.journal.events if e.kind == "retract"}
        return [e for e in self.journal.events if e.kind == "assert" and e.id not in retired]


def compile_case(case):
    rows = case["history"]
    sources = {
        agent: tuple(
            sorted({v.removeprefix("!") for a, v, _ in rows if a == agent and ":" not in v})
        )
        for agent, _, _ in rows
    }
    policy = pw.Policy("corrections", sources, ())
    log = _Log(policy)
    events = [
        log.issue(agent, "retract" if ":" in value else "assert", value, text)
        for agent, value, text in rows
    ]
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    journal = pw.Journal(policy, "review", events, boundaries=cuts)
    trial = Trial(
        case["name"], case["family"], policy, journal, case["writer"], case["request"], case["gold"]
    )
    require(len(trial.options) == 5, "expected four assertions")
    trial.check(trial.gold)
    return trial


def trials():
    cases = [compile_case(c) for c in decode((ROOT / "cases.json").read_bytes())]
    require(len(cases) == len({t.name for t in cases}) == 60, "expected 60 conversations")
    positions = Counter(t.options.index(t.gold) for t in cases)
    require([positions[i] for i in ORDERS] == [10, 10, 10, 10, 20], "changed target balance")
    return cases


def exact(t):
    match = re.fullmatch(r"(?i:correct) @([a-z][a-z0-9_-]{0,47}:[1-9][0-9]{0,3})\.?", t.request)
    return match[1] if match else None


_STOP = set(
    "a an the my our your is was to in of on for at it i me we please correct correction change fix update revise result report claim statement entry job".split()
)


def _terms(text):
    return set(re.findall("[a-z0-9]+", text.lower())) - _STOP


def lexical(t):
    if "@" in t.request:
        return exact(t)
    wanted = _terms(t.request)
    best, choice = 0, None
    for e in t.active:
        if e.agent == t.writer:
            shared = len(wanted & _terms(e.value + " " + e.evidence))
            if shared and shared >= best:
                best, choice = shared, e.id
    return choice


def menu(t, rotation):
    return t.options[rotation:] + t.options[:rotation]


def render(t, rotation, model):
    active = {e.id for e in t.active}
    history = []
    for e in t.journal.events:
        state = "withdraws" if e.kind == "retract" else "active" if e.id in active else "withdrawn"
        history.append(f"{e.id} ({state} {e.value}): {e.evidence}")
    choices = [
        f"{letter} = {target or 'Ask for clarification'}"
        for letter, target in zip(LETTERS, menu(t, rotation), strict=True)
    ]
    system = (
        "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
        if model == "smol"
        else ""
    )
    start = "" if model == "smol" else "<think>\n\n</think>\n\n"
    return (
        system + "<|im_start|>user\nWhich earlier assertion does the writer want to correct? "
        "Choose only an active assertion by that writer. If the request does not identify "
        "exactly one such assertion, ask for clarification. @ marks an exact reference. "
        "! means false.\nHistory, oldest first:\n"
        + "\n".join(history)
        + f"\nRequest from {t.writer}: {t.request}\n"
        + "\n".join(choices)
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n"
        + start
        + "Answer:"
    )


def fingerprint():
    files = [
        "PLAN.md",
        "cases.json",
        "language.py",
        "predict.py",
        "score.py",
        "../menu_order/run.py",
    ]
    return stamp(
        [
            {f: sha256((ROOT / f).read_bytes()).hexdigest() for f in files},
            sha256((Path(pw.__file__).parent / "correction_target.py").read_bytes()).hexdigest(),
            MODELS,
            PACKAGES,
            [
                [t.journal.pin, t.gold, [stamp(render(t, i, m)) for m in MODELS for i in ORDERS]]
                for t in trials()
            ],
        ]
    )
