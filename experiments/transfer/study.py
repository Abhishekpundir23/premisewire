"""Compile the frozen histories into a deterministic, label-blind inference schedule."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from premisewire import Policy, canonical, parse
from premisewire.protocol import decode

from .checkers import conventional, replay

ROOT = Path(__file__).parent
LETTERS = "ABCDE"
ORDERS = {"primary": 0, "rotated": 2}
VERDICTS = ("supported", "refuted", "unknown", "conflict")
READINGS = ("yes", "no", "unclear", "withdraw")
MODELS = {
    "0.6B": {
        "repo": "Qwen/Qwen3-0.6B-MLX-4bit",
        "revision": "173234aa840d113125e9f2271100ddbaf16c9620",
        "assets": "5286d58945a95b3b89a74fda745fafbfa1a50e00194537431842c2d3ab246446",
    },
    "1.7B": {
        "repo": "Qwen/Qwen3-1.7B-MLX-4bit",
        "revision": "21457c6f51ed54a7c16e988c0844db973815c137",
        "assets": "4ae4330f7cfcaef8c6decd81d3418a77bdd7d083cbc3033326b5b8dbc89c1282",
    },
}
_DESCRIPTIONS = {
    "yes": "The report answers the question yes.",
    "no": "The report answers the question no.",
    "unclear": "The report gives no definite answer, e.g. pending or inconclusive.",
    "withdraw": "The writer explicitly withdraws the referenced report.",
    "supported": "The goal has positive support only.",
    "refuted": "The goal has negative support only.",
    "unknown": "Neither sign of the goal is established.",
    "conflict": "Both signs of the goal are established.",
    "abstain": "I cannot choose a label reliably.",
}


def fingerprint():
    """Bind archives to the questions, scoring, design and runner used before inference."""
    files = (
        "PLAN.md",
        "cases.json",
        "study.py",
        "predict.py",
        "checkers.py",
        "agreement.py",
        "score.py",
    )
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files}
    return hashlib.sha256(canonical(hashes).encode()).hexdigest()


@dataclass(frozen=True)
class Task:
    arm: str
    text: str
    options: tuple[str, ...]

    @property
    def key(self):
        return hashlib.sha256(self.text.encode()).hexdigest()


@dataclass(frozen=True)
class Trial:
    name: str
    policy: Policy
    goal: str
    expected: str
    reports: list[dict]
    labels: list[str]
    direct: Task
    extraction: list[Task]


def _task(arm, body, order):
    labels = (*(VERDICTS if arm == "direct" else READINGS), "abstain")
    offset = ORDERS[order]
    options = labels[offset:] + labels[:offset]
    menu = "\n".join(
        f"{letter} = {_DESCRIPTIONS[value]}" for letter, value in zip(LETTERS, options, strict=True)
    )
    # The two pinned tokenizer templates differ in how they disable thinking.
    # Use identical literal input bytes for both checkpoints.
    text = (
        "<|im_start|>user\n"
        + body
        + "\n"
        + menu
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )
    return Task(arm, text, options)


def _report(row):
    ref = f" (references {row['ref']})" if row["ref"] else ""
    return f"{row['id']} [{row['atom']}]{ref} {row['text']}"


def _extract(row, questions, prior):
    reference = ""
    if row["ref"]:
        reference = "\nReferenced report: " + _report(prior[row["ref"]])
    return f"""Classify the current report alone. A reference by itself does not withdraw anything.
Question: {questions[row["atom"]]}{reference}
Current report: {_report(row)}"""


def _direct(policy, questions, goal, reports):
    definitions = "\n".join(f"{atom}: {q}" for atom, q in sorted(questions.items()))
    rules = "\n".join(f"IF {' AND '.join(r.body)} THEN {r.head}" for r in policy.rules)
    history = "\n".join(map(_report, reports))
    return f"""Decide the final status of {goal} from this policy and history.
Each report has a writer:number ID and a subject in brackets. A yes answer supports its
subject. A no answer supports its negation (!). Pending or inconclusive reports add nothing.
An explicit withdrawal cancels only the cited report. A reference alone cancels nothing.
Keep all other reports, even when they disagree. Missing evidence does not mean no.
Fire a rule only if each condition has the required sign and no opposite support.
A disputed condition satisfies neither sign. Apply all rules, including intermediate ones.
For the goal itself count both signs independently.
Subjects:
{definitions}
Rules:
{rules}
Reports in order:
{history}"""


def compile_cases(groups, order):
    """Return distinct model requests in run order plus the offline scoring key."""
    tasks, truths, trials = {}, {}, []
    seen = set()
    for group in groups:
        policy, history = parse(group["policy"])
        goal, questions = group["goal"], group["questions"]
        if history:
            raise ValueError("unexpected observations in policy")
        for case in group["cases"]:
            if case["id"] in seen:
                raise ValueError("duplicate case")
            seen.add(case["id"])
            reports = [{k: r[k] for k in ("id", "atom", "ref", "text")} for r in case["reports"]]
            labels = [r["gold"] for r in case["reports"]]
            expected = case["expected"]
            if expected not in VERDICTS or not labels or any(v not in READINGS for v in labels):
                raise ValueError("invalid gold")
            for check in (conventional, replay):
                if check(policy, reports, labels, goal) != expected:
                    raise ValueError(f"gold mismatch for {case['id']}")
            direct = _task("direct", _direct(policy, questions, goal, reports), order)
            extraction, prior = [], {}
            for row in reports:
                extraction.append(_task("extract", _extract(row, questions, prior), order))
                prior[row["id"]] = row
            # Alternate which arm goes first. Cache strictly identical prompts only.
            pending = list(zip(extraction, labels, strict=True))
            pending.insert(0 if len(trials) % 2 == 0 else len(pending), (direct, expected))
            for task, truth in pending:
                if (
                    tasks.setdefault(task.key, task) != task
                    or truths.setdefault(task.key, truth) != truth
                ):
                    raise ValueError("ambiguous prompt or inconsistent gold")
            trials.append(
                Trial(case["id"], policy, goal, expected, reports, labels, direct, extraction)
            )
    return tasks, trials


def schedule(order):
    return compile_cases(decode((ROOT / "cases.json").read_bytes()), order)
