"""Four label-blind views of each authorized historical interval."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

import premisewire
from premisewire import canonical
from premisewire.model import WireError

from ..scope.study import MODELS as MODELS
from ..scope.study import PACKAGES as PACKAGES
from .corpus import cases

ROOT = Path(__file__).parent
ARMS = ("jobs", "events", "plain", "ends")
QUESTIONS = ("current", "continuous", "citation")
ORDERS = (("yes", "no", "unknown"), ("no", "unknown", "yes"))
LETTERS = "ABC"
MAX_PROMPT = 1024
_STATUS = {"supported": "pass", "refuted": "fail", "unknown": "unknown"}
_QUESTIONS = {
    "current": "Do the required jobs pass at the LAST observation? Ignore all earlier results.",
    "continuous": "Did the required jobs stay passing throughout the WHOLE interval? "
    "Any observed failure means no, even if fixed. Otherwise an outage, unknown "
    "observation, omitted middle or skipped attempt number means unknown.",
    "citation": "Does the FIRST job receipt still match at the LAST observation? "
    "Compare the two receipts only. A different attempt or different decisive job evidence "
    "means no. If the final observation is unavailable or receipts cannot be compared, answer unknown.",
}


def _direct(sample):
    """Application baseline derived directly from job outcomes, without the patch reader."""
    decisive = []
    verdict = "pass"
    for name, job in sorted(sample["jobs"].items()):
        result = job["conclusion"]
        if result in ("success", "failure", "timed_out"):
            decisive.append((name, job["id"], result))
            if result != "success":
                verdict = "fail"
        elif verdict != "fail":
            verdict = "unknown"
    return verdict, (sample["attempt"], tuple(decisive))


def _records(case):
    # Construct the two summaries independently and check their informational parity.
    samples = case.feed["samples"]
    first = samples[0]
    verdict, proof = _direct(first)
    receipts = [proof]
    proof_id = 1
    table = [(first["attempt"], _STATUS[first["status"]], 1)]
    plain = [(first["attempt"], verdict, 1)]
    for event, sample in zip(case.impact()["events"], samples[1:], strict=True):
        if event["kind"] == "outage":
            table.append(None)
        else:
            if not event["receipt_current"]:
                proof_id += 1
            table.append((event["attempt"], _STATUS[event["after"]], proof_id))
        if sample is None:
            plain.append(None)
        else:
            status, key = _direct(sample)
            if key not in receipts:
                receipts.append(key)
            plain.append((sample["attempt"], status, receipts.index(key) + 1))
    if table != plain:
        raise ValueError("summary disagrees with the job baseline")
    return table, plain


def evidence(case, arm):
    if case.grant != "both":
        raise WireError("no model input for a withheld history")
    samples = case.feed["samples"]
    if arm == "jobs":
        lines = ["attempt | job name, ID, state, outcome"]
        for sample in samples:
            if sample is None:
                lines.append("outage")
                continue
            rows = [
                [name, job["id"], job["status"], job["conclusion"]]
                for name, job in sorted(sample["jobs"].items())
            ]
            lines.append(f"{sample['attempt']} | {canonical(rows)}")
        return "\n".join(lines)
    if arm == "ends":
        last = _STATUS[samples[-1]["status"]] if samples[-1] else "outage"
        return (
            f"First verdict: {_STATUS[samples[0]['status']]}\nMiddle omitted\nLast verdict: {last}"
        )
    if arm not in ("plain", "events"):
        raise ValueError("unknown interval view")
    table, plain = _records(case)
    if arm == "events":
        return "\n".join(
            ["attempt | verdict | receipt"]
            + [f"{r[0]} | {r[1]} | R{r[2]}" if r else "outage" for r in table]
        )
    return "\n".join(
        f"Attempt {r[0]} had verdict {r[1]} with receipt R{r[2]}." if r else "There was an outage."
        for r in plain
    )


def prompt(view, question, order):
    menu = "\n".join(f"{letter}. {name}" for letter, name in zip(LETTERS, order, strict=True))
    return (
        "<|im_start|>user\n"
        "Read a build history in time order. All required jobs must succeed for a pass. "
        "Failure or timed_out on any required job means fail. Otherwise incomplete jobs "
        "mean unknown. An outage means no observation. A job receipt identifies the attempt "
        "and decisive results (job IDs and success, failure or timed_out). "
        "Use only the evidence shown. Choose unknown if it is insufficient.\n"
        f"History:\n{view}\nQuestion: {_QUESTIONS[question]}\n{menu}\nAnswer with one letter."
        "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


@dataclass(frozen=True)
class Task:
    case: str
    arm: str
    question: str
    order: int
    text: str

    @property
    def key(self):
        return sha256(self.text.encode()).hexdigest()


def schedule(records):
    tasks = []
    for case in records:
        if case.grant != "both":
            continue
        for arm in ARMS:
            view = evidence(case, arm)
            for question in QUESTIONS:
                for index, order in enumerate(ORDERS):
                    tasks.append(
                        Task(case.key, arm, question, index, prompt(view, question, order))
                    )
    return tasks


def design():
    records = cases()
    tasks = schedule(records)
    unique = {t.key: t.text for t in tasks}
    if len(records) != 91 or len(tasks) != 2016 or len(unique) != len({t.text for t in tasks}):
        raise ValueError("unexpected interval design or prompt collision")
    sources = {}
    for root, prefix, names in [
        (
            ROOT,
            "study",
            (
                "PLAN.md",
                "corpus.py",
                "predict.py",
                "study.py",
                "score.py",
                "../retelling/predict.py",
                "../transfer/predict.py",
            ),
        ),
        (
            Path(premisewire.__file__).parent,
            "host",
            (
                "review_interval.py",
                "observer.py",
                "run_patch.py",
                "github.py",
                "receipt.py",
                "protocol.py",
            ),
        ),
    ]:
        for name in names:
            sources[f"{prefix}/{name}"] = sha256((root / name).read_bytes()).hexdigest()
    value = dict(
        sources=sources,
        models=MODELS,
        packages=PACKAGES,
        records=[asdict(r) for r in records],
        bindings=[[t.key, t.case, t.arm, t.question, t.order] for t in tasks],
    )
    fingerprint = sha256(canonical(value).encode()).hexdigest()
    return fingerprint, records, tasks, dict(sorted(unique.items()))
