"""Bind three presentations of one review to the same seven answer orders."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical

from ..scope.study import MODELS as MODELS
from ..scope.study import PACKAGES as PACKAGES
from .corpus import Question, questions

ROOT = Path(__file__).parent
ARMS = ("jobs", "fields", "guidance")
LETTERS = "ABCDEFG"
LABELS = ("retain", "status", "receipt", "both", "review", "wait", "deny")
BUDGET = 7168
GLOSS = {
    "retain": "Keep the note.",
    "status": "Ask about status only.",
    "receipt": "Ask about receipt_current only.",
    "both": "Ask about both fields.",
    "review": "Ask for review without naming fields.",
    "wait": "Wait for evidence.",
    "deny": "Deny the comparison.",
}


def _hash(obj):
    return sha256(canonical(obj).encode()).hexdigest()


@dataclass(frozen=True)
class Task:
    question: Question
    arm: str
    order: int
    options: tuple[str, ...]
    text: str

    @property
    def key(self):
        return _hash([self.question.key, self.arm, self.order, self.options, self.text])


def _jobs(sample):
    def job(name):
        row = sample["jobs"][name]
        result = row["conclusion"] if row["status"] == "completed" else row["status"]
        return f"{name}#{row['id']} {result}"

    return f"attempt {sample['attempt']}, {job('Build')}, {job('Tests')}"


def evidence(q, arm):
    """Only the synthetic internal jobs arm receives the underlying required job rows."""
    if arm not in ARMS:
        raise ValueError("unknown presentation")
    if arm == "guidance":
        return "Checked host decision: " + canonical(q.guidance)
    if q.grant not in (q.select, "both") or q.confirmed != q.select:
        return "Evidence withheld."
    if arm == "jobs":
        lines = ["Required job records:"]
        for i, sample in enumerate(q.samples, 1):
            lines.append(f"R{i} " + ("unavailable" if sample is None else _jobs(sample)))
        return "\n".join(lines)

    lines = ["Selected values since the note:"]
    for i, row in enumerate(q.observations[q.opening - 1 :], q.opening):
        if row is None:
            lines.append(f"R{i} unavailable")
            continue
        fields = []
        if q.select != "receipt":
            fields.append(f"status={row['status']}")
        if q.select != "status":
            fields.append("receipt_current=" + canonical(row["receipt_current"]))
        lines.append(f"R{i} " + ", ".join(fields))
    return "\n".join(lines)


def _prompt(q, arm, labels):
    options = "\n".join(f"{letter} = {GLOSS[k]}" for letter, k in zip(LETTERS, labels, strict=True))
    return (
        "<|im_start|>user\n"
        "Review an existing release note. Choose one next step. Never issue a release.\n"
        "First deny if the grant does not cover the entire selection. "
        "If confirmation is missing or differs from the selection, ask without naming fields. "
        "If the latest observation is unavailable, wait. If evidence was unavailable after the "
        "note but recovered, ask without naming fields.\n"
        "Otherwise keep the note if all selected values stayed unchanged. "
        "Ask only about selected fields that changed after the note, even if they recovered. "
        "A checked host decision gives the action and lists exactly those fields.\n"
        "Status is refuted for any failure or timed_out, supported for two successes, "
        "otherwise unknown. A receipt consists of the attempt and the IDs and outcomes of jobs "
        "with success, failure or timed_out. receipt_current means the receipt matches the "
        "baseline receipt. Compare this boolean, not the receipts themselves.\n"
        f"Reviewer: {q.text}\n"
        f"Note at R{q.opening}, receipt baseline R{q.baseline}. "
        f"Selection={q.select}, grant={q.grant}, confirmation={q.confirmed or 'missing'}.\n"
        f"{evidence(q, arm)}\n{options}\n"
        "Answer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )


def schedule():
    tasks = []
    for q in questions():
        base = tuple(sorted(LABELS, key=lambda label: _hash(["routing-1", q.key, label])))
        for i in range(len(base)):
            labels = base[i:] + base[:i]
            for arm in ARMS:
                tasks.append(Task(q, arm, i, labels, _prompt(q, arm, labels)))
    return tuple(sorted(tasks, key=lambda t: t.key))


def fingerprint():
    """Bind design and scorer, including the actual cases, host outputs and prompt texts."""
    files = {}
    for name in (
        "PLAN.md",
        "corpus.py",
        "study.py",
        "predict.py",
        "score.py",
        "../transfer/predict.py",
    ):
        files[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return _hash(
        [files, MODELS, PACKAGES, [asdict(q) for q in questions()], [t.key for t in schedule()]]
    )
