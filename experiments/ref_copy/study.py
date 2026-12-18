"""Three presentations of each selection in both menu orders."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical

from ..scope.study import MODELS as MODELS
from ..scope.study import PACKAGES as PACKAGES
from .corpus import FIELDS, Case

ARMS = ("literal", "ref", "alias")
MAX_PROMPT = 384
MAX_OUTPUT = 64
ROOT = Path(__file__).parent


@dataclass(frozen=True)
class Task:
    case: Case
    target: int
    reverse: bool
    arm: str

    def payload(self, choice):
        atom = {
            "alias": ("a", "b")[choice ^ self.reverse],
            "literal": self.case.values[choice]["after"],
            "ref": self.case.refs[choice],
        }[self.arm]
        return canonical([atom])

    @property
    def text(self):
        menu = "\n".join(
            FIELDS[i] + " = " + self.payload(i) for i in ((1, 0) if self.reverse else (0, 1))
        )
        return (
            "<|im_start|>user\n"
            "Copy the JSON array next to the requested field. "
            "Return only this array, exactly as written. No explanation or Markdown.\n"
            f"Note: {self.case.name}\n{menu}\nRequested field: {FIELDS[self.target]}"
            "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        )

    @property
    def key(self):
        return sha256(self.text.encode()).hexdigest()


def schedule(records):
    tasks = [
        Task(case, target, reverse, arm)
        for case in records
        for target in (0, 1)
        for reverse in (False, True)
        for arm in ARMS
    ]
    if len(tasks) != 96 or len({t.key for t in tasks}) != 96:
        raise ValueError("expected 96 unique menus and requests")
    return sorted(tasks, key=lambda t: t.key)


def fingerprint(records):
    paths = (
        "PLAN.md",
        "corpus.py",
        "study.py",
        "predict.py",
        "score.py",
        "../direction/corpus.py",
        "../retelling/predict.py",
        "../transfer/predict.py",
        "../../src/premisewire/review_refs.py",
        "../../src/premisewire/review_direction.py",
        "../../src/premisewire/review_tool.py",
    )
    design = dict(
        files={path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths},
        packages=PACKAGES,
        models=MODELS,
        records=[asdict(c) for c in records],
        prompts=[t.key for t in schedule(records)],
    )
    return sha256(canonical(design).encode()).hexdigest()
