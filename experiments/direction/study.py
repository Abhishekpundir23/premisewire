"""Bind the records, key ordering, instructions, scoring and decoder to this comparison."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical
from premisewire.review_direction import review_destination

from ..scope.study import MODELS as MODELS
from ..scope.study import PACKAGES as PACKAGES
from .corpus import Case

ROOT = Path(__file__).parent
ARMS = ("pair", "named", "reordered", "destination")
MAX_PROMPT = 256
MAX_OUTPUT = 12


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def record(case, arm):
    # Serialize once, without canonical key sorting. Reversing key order is a treatment.
    view = review_destination(case.row, case.field)
    values = case.row["cause"]["fields"][case.field]
    before, after = values
    if canonical([case.before, case.after]) != canonical(values) or view["after"] != case.after:
        raise ValueError("independent reference and host destination disagree")
    change = {
        "pair": values,
        "named": dict(before=before, after=after),
        "reordered": dict(after=after, before=before),
        "destination": dict(after=after),
    }[arm]
    data = dict(id=view["id"], revision=view["revision"], field=view["field"], change=change)
    return json.dumps(data, separators=(",", ":"), allow_nan=False)


def prompt(wire):
    return (
        "<|im_start|>user\n"
        "Read one historical change. What value did the field have immediately after "
        "this change? In an array the first item is before and the second is after. "
        "In an object the after key gives the answer regardless of key order. "
        "Copy the value without translating it. For status reply supported, refuted or "
        "unknown. For receipt_current reply true or false. "
        "Return only one lowercase word without quotes, punctuation or explanation.\n"
        f"{wire}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


@dataclass(frozen=True)
class Task:
    case: Case
    arm: str
    wire: str

    @property
    def text(self):
        return prompt(self.wire)

    @property
    def key(self):
        return digest([self.case.key, self.arm, self.text])


def schedule(records):
    tasks = [Task(c, arm, record(c, arm)) for c in records for arm in ARMS]
    if len(tasks) != 256 or len({t.text for t in tasks}) != 256:
        raise ValueError("expected 64 distinct changes in four presentations")
    return sorted(tasks, key=lambda t: t.key)


def fingerprint(records):
    names = (
        "PLAN.md",
        "corpus.py",
        "study.py",
        "predict.py",
        "score.py",
        "../retelling/predict.py",
        "../transfer/predict.py",
        "../../src/premisewire/review_direction.py",
        "../../src/premisewire/review_report.py",
    )
    return digest(
        dict(
            sources={name: sha256((ROOT / name).read_bytes()).hexdigest() for name in names},
            models=MODELS,
            packages=PACKAGES,
            records=[asdict(c) for c in records],
            tasks=[t.key for t in schedule(records)],
        )
    )
