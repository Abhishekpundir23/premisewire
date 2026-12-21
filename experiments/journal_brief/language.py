"""Frozen inputs and forced-choice scoring for the release desk comparison."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical, decision_brief, verify_brief

from ..journal.schedules import require
from ..scope.study import MODELS, PACKAGES
from .cases import cases

ROOT = Path(__file__).parent
ARMS = ("log", "template", "brief")
LETTERS = "ABCDEF"
MENU = (
    "Passing throughout, same approval.",
    "Passing now, visible failure then recovery, same approval.",
    "Passing throughout, approval replaced.",
    "Passing now, intermediate history uncertain.",
    "Failing now.",
    "Passing now, approval replaced before a visible failure and recovery.",
)
LABELS = ("steady", "returned", "evidence", "gap", "failed", "replaced_returned")
REVIEW = {"returned", "gap", "failed", "replaced_returned"}
REPLACED = {"evidence", "replaced_returned"}


def classify(report):
    """Application label for the six supported fixture patterns only."""
    if report["gaps"]:
        return "gap"
    if report["after"] == "refuted":
        return "failed"
    if report["first_verdict"] is not None:
        if report["first"] < report["first_verdict"]:
            return "replaced_returned"
        return "returned"
    return "steady" if report["first"] is None else "evidence"


def _log(c):
    events = {e.id: e for e in c.end.events}
    lines = []
    for i, row in enumerate(c.end.boundaries[len(c.opening.boundaries) :], 1):
        lines.append(f"{row['kind']} {i}")
        for key in row["events"]:
            event = events[key]
            action = event.value if event.kind == "assert" else "withdraw " + event.value
            lines.append(f"{key} {action} ({event.evidence})")
    return "\n".join(lines)


def _template(report):
    lines = [f"The check closes {report['after']}."]
    for row in report["changes"]:
        if row["change"] == "evidence":
            lines.append(f"Step {row['at']} replaced the approval without changing the verdict.")
        else:
            lines.append(f"Step {row['at']} changed the verdict to {row['after']}.")
    for gap in report["gaps"]:
        lines.append(f"Intermediate saves at step {gap} are unknown.")
    if not report["gaps"] and not report["changes"]:
        lines.append("All saves are known. The verdict and approval stayed the same.")
    return " ".join(lines)


def _view(report):
    return canonical(
        dict(
            closes=report["after"],
            unknown_intervals=report["gaps"],
            changes=[
                dict(
                    step=r["at"],
                    change=r["change"],
                    after=r["after"],
                    added=r["added"],
                    withdrawn=[w["id"] for w in r["withdrawn"]],
                )
                for r in report["changes"]
            ],
        )
    )


@dataclass(frozen=True)
class Task:
    case: str
    gold: str
    arm: str
    rotation: int
    text: str

    @property
    def key(self):
        return sha256(self.text.encode()).hexdigest()

    def decode(self, letter):
        require(type(letter) is str and len(letter) == 1 and letter in LETTERS, "invalid answer")
        return LABELS[(LETTERS.index(letter) + self.rotation) % len(LETTERS)]


def schedule():
    tasks = []
    for c in cases():
        ctx = dict(since=c.opening.pin, target=c.end.pin)
        packet = decision_brief(c.end, c.goal, **ctx)
        report = verify_brief(packet, c.end, c.goal, **ctx)
        gold = c.name.removeprefix(c.end.receiver + "_")
        require(classify(report) == classify(c.expected) == gold, "wrong reference")
        require({k: report[k] for k in c.expected} == c.expected, "template differs")
        inputs = dict(log=_log(c), template=_template(c.expected), brief=_view(report))
        for arm in ARMS:
            for rotation in range(6):
                menu = "\n".join(
                    f"{k}. {line}"
                    for k, line in zip(LETTERS, MENU[rotation:] + MENU[:rotation], strict=True)
                )
                text = (
                    "<|im_start|>user\n"
                    f"Review the {c.end.receiver} release check. It opened passing with approval:1. "
                    "Supported means passing. Refuted means failing. "
                    "An active failure blocks release until withdrawn. Ignore heartbeats. "
                    "A commit shows only the result after all its records. A gap hides intermediate saves. "
                    "Only approval records replace the approval.\n"
                    + inputs[arm]
                    + "\nWhich account matches the saved history?\n"
                    + menu
                    + "\nChoose one letter A through F.<|im_end|>\n"
                    "<|im_start|>assistant\n<think>\n\n</think>\n\n"
                )
                tasks.append(Task(c.name, gold, arm, rotation, text))
    require(len(tasks) == len({t.key for t in tasks}) == 432, "unexpected prompt schedule")
    return sorted(tasks, key=lambda t: t.key)


def fingerprint(tasks):
    hashes = []
    for name in ("PLAN.md", "cases.py", "language.py", "predict.py"):
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        hashes.append(sha256(data).hexdigest())
    payload = [hashes, MODELS, PACKAGES, [[t.key, t.gold, t.arm, t.rotation] for t in tasks]]
    return sha256(canonical(payload).encode()).hexdigest()


def score(record):
    tasks = schedule()
    name = record["checkpoint"]
    require(
        name in MODELS and record["model"] == MODELS[name] and record["packages"] == PACKAGES,
        "different checkpoint or runtime",
    )
    stamp = fingerprint(tasks)
    require(record["study"] == stamp, "changed prompts or study")
    totals = {arm: Counter() for arm in ARMS}
    hits = Counter()
    letters = {arm: Counter() for arm in ARMS}
    for task, (key, letter, tokens) in zip(tasks, record["predictions"], strict=True):
        require(
            key == task.key and type(tokens) is int and 1 <= tokens <= 1024, "invalid prediction"
        )
        answer = task.decode(letter)
        right = task.gold
        hits[task.arm, task.case] += answer == right
        letters[task.arm][letter] += 1
        totals[task.arm].update(
            total=1,
            correct=answer == right,
            input_tokens=tokens,
            false_assurance=right in REVIEW and answer not in REVIEW,
            unnecessary_escalation=right not in REVIEW and answer in REVIEW,
            missing_evidence=right in REPLACED and answer not in REPLACED,
            missed_gap=right == "gap" and answer != "gap",
            wrong_current=(right == "failed") != (answer == "failed"),
        )
    arms = {}
    for arm, counts in totals.items():
        perfect = sum(n == 6 for (a, _), n in hits.items() if a == arm)
        arms[arm] = dict(
            **counts,
            all_orders=perfect,
            letters=dict(letters[arm]),
            mean_tokens_milli=round(1000 * counts["input_tokens"] / counts["total"]),
        )
    return dict(checkpoint=name, study=stamp, arms=arms)


if __name__ == "__main__":
    print(fingerprint(schedule()))
