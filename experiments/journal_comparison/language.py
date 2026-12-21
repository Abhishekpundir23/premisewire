"""Freeze the two questions and the three views before generation."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical, compare_journals, verify_comparison

from ..journal.schedules import require
from ..scope.study import MODELS, PACKAGES
from .cases import cases

VIEWS = ("log", "template", "checked")
LABELS = ("same", "different", "uncertain")
QUESTIONS = ("evidence", "verdict")
PROMPT_LIMIT = 2048
OUTPUT_LIMIT = 8
ROOT = Path(__file__).parent


@dataclass(frozen=True)
class Task:
    case: str
    view: str
    question: str
    order: int
    gold: str
    split: bool
    text: str

    @property
    def key(self):
        return sha256(self.text.encode()).hexdigest()


def _records(desk):
    lines = [f"Desk {desk.receiver}"]
    index = {e.id: e for e in desk.events}
    for i, group in enumerate(desk.boundaries, 1):
        lines.append(f"{group['kind']} {i}")
        for key in group["events"]:
            e = index[key]
            action = e.value if e.kind == "assert" else "withdraw " + e.value
            lines.append(f"{key} {action} ({e.evidence})")
    return "\n".join(lines)


def _views(case):
    args = (case.left, case.right, case.goal)
    pins = dict(left_target=case.left.pin, right_target=case.right.pin)
    packet = canonical(compare_journals(*args, **pins)).encode()
    report = verify_comparison(packet, *args, **pins)
    gold = {k: case.expected[k]["result"] for k in QUESTIONS}
    checked = {k: report[k]["result"] for k in QUESTIONS}
    require(gold == checked, "application and comparison disagree")
    return dict(
        log=(
            "Start with no facts. Each commit shows the endpoint only. A gap can hide intermediate saves. "
            "Only active assertions count. Ignore heartbeats. Evidence includes each active ID, "
            "claim and proof, including unused rule inputs. A withdrawal removes the named assertion. "
            "An exclamation mark negates a claim. A disputed claim satisfies neither sign. "
            "Approved and tests.pass together, or waiver and signed together, support release. "
            "Either tests.failed or hold refutes it. A verdict can be supported, refuted, both or neither. "
            "Compare each desk's sequence of changes, ignoring repeated states. With any gap, "
            "answer uncertain unless the closing states for the requested field differ.\n"
            + _records(case.left)
            + "\n"
            + _records(case.right)
        ),
        template=(
            f"The evidence history comparison is {gold['evidence']}. "
            f"The verdict history comparison is {gold['verdict']}."
        ),
        checked=canonical(checked),
    )


def schedule():
    tasks = []
    for c in cases():
        split = c.expected["evidence"]["result"] != c.expected["verdict"]["result"]
        for view, body in _views(c).items():
            for question in QUESTIONS:
                for i in range(3):
                    labels = ", ".join(LABELS[i:] + LABELS[:i])
                    text = (
                        "<|im_start|>user\nCompare two release reviews.\n" + body + "\n"
                        f"What is the {question} history comparison? "
                        f"Answer with just one word from this list: {labels}.<|im_end|>\n"
                        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
                    )
                    tasks.append(
                        Task(c.name, view, question, i, c.expected[question]["result"], split, text)
                    )
    require(len(tasks) == 576, "unexpected study size")
    answers = {}
    for t in tasks:
        require(t.gold == answers.setdefault(t.key, t.gold), "same prompt with two answers")
    return tasks


def fingerprint(tasks):
    files = {}
    for name in ("PLAN.md", "cases.py", "language.py", "predict.py", "score.py"):
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        files[name] = sha256(data).hexdigest()
    rows = [[t.case, t.view, t.question, t.order, t.gold, t.split, t.key] for t in tasks]
    return sha256(canonical([files, MODELS, PACKAGES, rows]).encode()).hexdigest()


if __name__ == "__main__":
    print(fingerprint(schedule()))
