"""Generate displays without including a target, approval or permission in the prompt."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random

import premisewire as pw

from ..report_focus.design import MODELS, MORE, PACKAGES, QWEN, SMOL, stamp
from ..report_focus.design import fingerprint as previous
from ..report_focus.replay import Screen
from .replay import HERE

LETTERS = "ABCDEFGH"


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
            "../../examples/report_append_demo.py",
            "../../integrations/node/report-append.mjs",
        )
    ]
    files.append(Path(pw.__file__).with_name("report_append.py"))
    return stamp([previous(), [sha256(path.read_bytes()).hexdigest() for path in files]])


def metadata(model, frozen):
    ids = (*SMOL, 407) if model == "smol" else (*QWEN, 472)
    return dict(study=frozen, model=MODELS[model], packages=PACKAGES, choices=list(ids))


@dataclass(frozen=True)
class Job:
    question: str
    screen: Screen
    reverse: bool
    extra: tuple[str, ...] = ()

    @property
    def partial(self):
        return self.screen.more and not self.extra

    @property
    def names(self):
        return self.screen.labels + self.extra

    def options(self):
        return self.names + ((MORE,) if self.partial else ()) + (None,)

    def letters(self):
        codes = LETTERS[::-1] if self.reverse else LETTERS
        return codes[: len(self.names)] + (codes[7] if self.partial else "") + codes[6]

    def render(self, model):
        letters = self.letters()
        lines = []
        if self.screen.heading:
            lines.append(f"Fill the blank in {self.screen.heading} for the following rows.")
        for i, row in enumerate(self.screen.rows):
            lines.append(f"{letters[i]} = {row}")
        if self.extra:
            lines.append("Other reports")
            for i, name in enumerate(self.extra, len(self.screen.rows)):
                lines.append(f"{letters[i]} = {name}")
        if self.partial:
            lines.append(f"{letters[-2]} = Show all reports")
        lines.append(f"{letters[-1]} = None of these")
        system = (
            "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
            if model == "smol"
            else ""
        )
        start = "" if model == "smol" else "<think>\n\n</think>\n\n"
        expand = "To see other names choose Show all reports. " if self.partial else ""
        return (
            system
            + "<|im_start|>user\nChoose a report only if the request identifies one. "
            + expand
            + "If missing or ambiguous choose None of these.\nRequest: "
            + self.question
            + "\n"
            + "\n".join(lines)
            + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n"
            + start
            + "Answer:"
        )


def schedule(cases):
    jobs = {}
    for case in cases:
        for reverse in (False, True):
            for screen, extra in ((case.full, ()), (case.first, ()), (case.first, case.extra)):
                jobs[Job(case.question, screen, reverse, extra)] = None
    ordered = list(jobs)
    Random(92001).shuffle(ordered)
    return ordered
