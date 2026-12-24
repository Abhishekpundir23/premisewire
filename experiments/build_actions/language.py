"""Matched renderings of seven verified fields and six rotated options."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import premisewire as pw

from ..build_explanation.cases import stamp
from ..build_reopen.__main__ import inputs, raw
from ..build_reopen.policies import Host
from ..journal.schedules import require
from ..scope.study import MODELS, PACKAGES
from .cases import FROZEN, cases

VIEWS = ("menu", "prose")
LETTERS = "ABCDEF"
PROMPT_LIMIT = 1024
OUTPUT_LIMIT = 8
ROOT = Path(__file__).parent

RULES = (
    "Choose the next step for a saved comparison of two build histories. "
    "Both builds passed. The verdict alone cannot settle the evidence.\n"
    "Use these rules in order. A null value means missing.\n"
    "If status is current, keep the saved second answer, even if uncertain.\n"
    "If status is replaced, replace it with the new second answer, even if uncertain.\n"
    "If status is replan and first is present, use first alone when evidence is same "
    "or different, or plan a new question when evidence is uncertain.\n"
    "In every other case, hold the comparison. Never read an archive using the old plan.\n"
)


@dataclass(frozen=True)
class Task:
    name: str
    view: str
    rotation: int
    options: tuple[str, ...]
    gold: str
    packet: bytes
    text: str

    @property
    def key(self):
        return sha256(self.text.encode()).hexdigest()


def render(facts, options, view):
    if view == "menu":
        body = pw.canonical(facts)
    else:
        fields = {k: "null" if v is None else v for k, v in facts.items()}
        body = (
            "The current evidence is {evidence}. The first answer is {first}. "
            "There are {jobs} jobs. The saved evidence was {saved}. "
            "The second answer is {second}. The status is {status}. The verdict is {verdict}."
        ).format(**fields)
    labels = "\n".join(f"{k} {v}" for k, v in zip(LETTERS, options, strict=True))
    return (
        "<|im_start|>user\n"
        + RULES
        + body
        + "\n"
        + labels
        + "\nReply with only the letter of the correct next step.<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def consult(sample, rotation, function, *prefix):
    case, trial = sample["case"], sample["trial"]
    host = Host(trial)
    result = function(
        *prefix,
        *inputs(case),
        expected=case["host"],
        bookmark=case["bookmark"],
        rotation=rotation,
        **host.callbacks(),
    )
    require(host.reads == trial["reads"], "unexpected desk access")
    return result


def schedule():
    fixtures = list(cases())
    require(stamp(fixtures) == FROZEN, "changed cases")
    tasks = []
    for sample in fixtures:
        for rotation in range(len(LETTERS)):
            packet = raw(consult(sample, rotation, pw.build_action_menu))
            menu = consult(sample, rotation, pw.verify_build_action_menu, packet)
            for view in VIEWS:
                options = tuple(menu["options"])
                text = render(menu["facts"], options, view)
                tasks.append(
                    Task(sample["name"], view, rotation, options, sample["gold"], packet, text)
                )
    require(len({t.key for t in tasks}) == len(tasks) == 480, "unexpected prompt overlap")
    return tasks


def fingerprint(tasks):
    files = ("PLAN.md", "cases.py", "language.py", "predict.py", "score.py")
    hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in files}
    prompts = [(t.name, t.view, t.rotation, t.gold, t.key, t.packet.decode()) for t in tasks]
    return stamp([hashes, FROZEN, MODELS, PACKAGES, prompts])


if __name__ == "__main__":
    print(fingerprint(schedule()))
