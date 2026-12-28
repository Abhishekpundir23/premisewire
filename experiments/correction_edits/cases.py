"""Synthetic updates. The original reports and expected transitions are fixed before ranking."""

from dataclasses import dataclass
from itertools import product
from random import Random

from ..journal.schedules import require

CASES = (
    ("East map export", "West map export"),
    ("mobile draft sync", "desktop draft sync"),
    ("large label print", "small label print"),
    ("French caption check", "Spanish caption check"),
    ("morning stock import", "evening stock import"),
    ("green sensor test", "blue sensor test"),
    ("June timesheet upload", "July timesheet upload"),
    ("Atlas invoice preview", "Atlas receipt preview"),
)
ANSWERS = ("supported", "refuted", "conflict", "unknown")
ARMS = ("conversation", "operations", "answer")
ORDERS = range(4)


@dataclass(frozen=True)
class Case:
    name: str
    subject: str
    nearby: str
    passed: bool
    agrees: bool
    withdraw: bool
    reverse: bool

    @property
    def prior(self):
        return "supported" if self.passed else "refuted"

    @property
    def expected(self):
        if self.withdraw:
            return self.prior if self.agrees else "unknown"
        if self.agrees:
            return "conflict"
        return "refuted" if self.passed else "supported"

    @property
    def reports(self):
        reports = [
            ("qa", "item.pass", self.passed, self.subject),
            ("qa", "nearby.pass", not self.passed, self.nearby),
            (
                "audit",
                "item.pass" if self.agrees else "nearby.pass",
                self.passed,
                self.subject if self.agrees else self.nearby,
            ),
        ]
        return reports[::-1] if self.reverse else reports

    @property
    def evidence(self):
        if self.withdraw:
            return f"I withdraw my result for the {self.subject}. I have no replacement."
        return f"I correct my result for the {self.subject}. It actually {word(not self.passed)}."

    def reference(self):
        # This independent rule is sufficient for one report per source and item.
        state = {(writer, item): passed for writer, item, passed, _ in self.reports}
        old = state.pop(("qa", "item.pass"))
        if not self.withdraw:
            state["qa", "item.pass"] = not old
        current = {v for (_, item), v in state.items() if item == "item.pass"}
        return {
            (): "unknown",
            (True,): "supported",
            (False,): "refuted",
            (False, True): "conflict",
        }[tuple(sorted(current))]


def word(passed):
    return "passed" if passed else "failed"


def cases():
    rows = []
    for group, (subject, nearby) in enumerate(CASES):
        for i, (passed, agrees, withdraw) in enumerate(product((False, True), repeat=3)):
            rows.append(
                Case(
                    f"case-{group}-{i}",
                    subject,
                    nearby,
                    passed,
                    agrees,
                    withdraw,
                    bool((group + i) % 2),
                )
            )
    Random(84001).shuffle(rows)
    require(len(rows) == len({c.name for c in rows}) == 64, "wrong case count")
    require(all(c.reference() == c.expected for c in rows), "reference mismatch")
    return rows


def menu(rotation):
    return ANSWERS[rotation:] + ANSWERS[:rotation]


def schedule():
    for n in range(64):
        for rotation in ORDERS:
            for shift in range(3):
                yield n, rotation, ARMS[(n + rotation + shift) % 3]


def render(case, rotation, arm, model, checked):
    require(arm in ARMS and checked == case.expected, "unverified answer")
    lines = [
        f"{writer.upper()}: The {name} {word(passed)}." for writer, _, passed, name in case.reports
    ]
    lines.append("QA: " + case.evidence)
    if arm == "operations":
        addition = "none" if case.withdraw else word(not case.passed)
        lines.append(
            f"Checked edit for the {case.subject}: remove QA's previous report. New QA report: {addition}."
        )
    if arm == "answer":
        lines.append(f"Checked status for the {case.subject}: {checked}.")
    options = [f"{letter} = {value}" for letter, value in zip("ABCD", menu(rotation), strict=True)]
    system = (
        "<|im_start|>system\nYou are a helpful AI assistant named SmolLM, trained by Hugging Face<|im_end|>\n"
        if model == "smol"
        else ""
    )
    start = "" if model == "smol" else "<think>\n\n</think>\n\n"
    return (
        system
        + "<|im_start|>user\nA correction replaces only that source's report for the named item. "
        "A withdrawal removes only that report. Other sources keep their reports. "
        "Only passes means supported. Only failures means refuted. Both means conflict. "
        "No reports means unknown.\n"
        + "\n".join(lines)
        + f"\nWhat is the current status of the claim that the {case.subject} passed?\n"
        + "\n".join(options)
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n"
        + start
        + "Answer:"
    )
