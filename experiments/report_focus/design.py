"""Generate the exact displays and constrained letter choices for each ranking."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random

import premisewire as pw

from ..report_questions.design import MODELS, PACKAGES, stamp
from ..report_questions.design import fingerprint as previous
from .replay import HERE, Screen

MORE = "<more>"
LETTERS = "ABCDEFG"
QWEN = (362, 425, 356, 422, 468, 434, 479)
SMOL = (330, 389, 340, 422, 414, 426, 452)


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
            "../report_questions/score.py",
            "../report_questions/replay.py",
            "../../examples/report_focus_demo.py",
            "../../integrations/node/report-focus.mjs",
        )
    ]
    files.append(Path(pw.__file__).with_name("report_focus.py"))
    return stamp([previous(), [sha256(path.read_bytes()).hexdigest() for path in files]])


def metadata(model, frozen):
    return dict(
        study=frozen,
        model=MODELS[model],
        packages=PACKAGES,
        choices=list(SMOL if model == "smol" else QWEN),
    )


@dataclass(frozen=True)
class Job:
    question: str
    screen: Screen
    reverse: bool

    def choices(self):
        items = list(zip(self.screen.labels, self.screen.rows, strict=True))
        if self.screen.more:
            items.append((MORE, "Show all reports"))
        items.append((None, "None of these"))
        return items[::-1] if self.reverse else items

    def render(self, model):
        options = [f"{LETTERS[i]} = {row}" for i, (_, row) in enumerate(self.choices())]
        heading = self.screen.heading
        template = f"Fill the blank in {heading} for each report row.\n" if heading else ""
        expand = "To see the other names choose Show all reports. " if self.screen.more else ""
        system = (
            "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
            if model == "smol"
            else ""
        )
        start = "" if model == "smol" else "<think>\n\n</think>\n\n"
        return (
            system
            + "<|im_start|>user\nChoose a report only if the request identifies one. "
            + expand
            + "If missing or ambiguous choose None of these.\nRequest: "
            + self.question
            + "\n"
            + template
            + "\n".join(options)
            + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n"
            + start
            + "Answer:"
        )


def schedule(cases):
    # Preserve insertion order before the shuffle. A full menu that is also
    # the initial view is a single job for each orientation.
    jobs = list(
        dict.fromkeys(
            Job(c.question, screen, reverse)
            for c in cases
            for screen in (c.full, c.focus)
            for reverse in (False, True)
        )
    )
    Random(91001).shuffle(jobs)
    return jobs
