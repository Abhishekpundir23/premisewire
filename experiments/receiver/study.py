"""Compile an ordered schedule and verify the decisions before running any model."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from premisewire import canonical, check_followup, trace_network, verify_trace
from premisewire.mcp import _Trace

from ..transfer.study import MODELS
from .cases import cases
from .reader import history, replay

ROOT = Path(__file__).parent
ARMS = ("history", "trace", "summary", "mcp")
ACTIONS = ("keep", "refresh", "withdraw", "pause", "request", "abstain")
LETTERS = "ABCDEF"
ROTATIONS = range(len(ACTIONS))
PACKAGES = {"mlx": "0.32.5", "mlx-lm": "0.32.2", "transformers": "5.27.1"}

_DESCRIPTIONS = {
    "keep": "Keep the existing record. Still supported with a current receipt.",
    "refresh": "Refresh the citation. Still supported but the receipt is no longer current.",
    "withdraw": "Withdraw the recommendation. The new verdict is refuted.",
    "pause": "Pause for review. The new verdict is unknown or conflict.",
    "request": "Request a snapshot. A required source is unavailable, so the verdict is null.",
    "abstain": "Abstain because I cannot choose a step reliably.",
}
_LEDGER = """Within each node, start with Earlier and apply Added. Each + adds a claim and
each - removes exactly the cited ID. ! is explicit negative evidence. For each
atom, positive only means supported, negative only refuted, both conflict and
neither unknown. A rule HEAD <- X & Y fires only if every premise holds without
opposition. X requires supported X, !X requires refuted X. Count a fired
head as another claim. A linked input has its source node's verdict. Names are local.
If the target or any ancestor is unavailable, the new verdict is null.
A receipt stays current only if all required sources are available and all
active observation IDs on every path to the goal match, including alternatives.
Ignore events unrelated to the goal."""


def fingerprint():
    """Freeze study code, checkpoint identities and reused asset validation."""
    names = ("PLAN.md", "cases.py", "reader.py", "study.py", "predict.py", "score.py")
    files = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    shared = (ROOT.parent / "transfer" / "predict.py").read_bytes()
    return sha256(canonical([files, MODELS, sha256(shared).hexdigest()]).encode()).hexdigest()


@dataclass(frozen=True)
class Question:
    key: str
    workflow: str
    target: str
    records: dict[str, str]
    expected: str
    status: str | None
    deterministic: str
    conventional: str
    host_us: dict[str, int]


@dataclass(frozen=True)
class Task:
    case: str
    arm: str
    rotation: int
    options: tuple[str, ...]
    text: str

    @property
    def key(self):
        # Different histories can legitimately project to identical model inputs.
        # Bind a measurement to its exact location as well as its literal prompt.
        return sha256(
            canonical([self.case, self.arm, self.rotation, self.text]).encode()
        ).hexdigest()


def _route(data):
    if data["after"] is None:
        return "request"
    if data["after"] == "supported":
        return "keep" if data["current"] else "refresh"
    return "withdraw" if data["after"] == "refuted" else "pause"


def _summary(data):
    missing = ", ".join(data["missing"]) or "none"
    current = "yes" if data["current"] else "no"
    return (
        f"Earlier verdict: {data['before']}. New verdict: {data['after'] or 'null'}. "
        f"Receipt still current: {current}. Missing sources: {missing}."
    )


def _projection(report, target):
    old, new = (report[side]["nodes"][target] for side in ("before", "after"))
    return {
        "before": old["status"],
        "after": new["status"],
        "current": old["receipt"] == new["receipt"],
        "missing": report["nodes"][target]["missing"],
    }


def _prepare(before, after, target, unavailable):
    # Timing is descriptive. Exclude cross-checks and prompt formatting.
    timings = {}

    def timed(key, function, *args, **kwargs):
        start = perf_counter_ns()
        answer = function(*args, **kwargs)
        timings[key] = (perf_counter_ns() - start) // 1000
        return answer

    args = (before, after, target, unavailable)
    ledger = timed("history", history, *args)
    plain = timed("replay", replay, *args)
    simple = timed("route", _route, plain)
    sources = dict(before=before, after=after, unavailable=unavailable)
    report = timed("sender", trace_network, **sources)
    checked = timed("verify", verify_trace, report, **sources)
    data = timed("projection", _projection, checked, target)
    followup = timed("followup", check_followup, report, target, **sources)
    server = timed("mcp_start", _Trace, before, after, unavailable)
    tool = timed("mcp_call", server.call, "inspect_decision", {"node": target})
    if not (
        plain == data
        and tool["before"] == data["before"] == "supported"
        and tool["after"] == data["after"] == followup["after"]
        and tool["missing"] == data["missing"] == followup["missing"]
        and (tool["state"] == "current") == data["current"] == followup["receipt_current"]
        and tool["after_snapshot"] == checked["after"]["fingerprint"]
        and tool["before_snapshot"] == checked["before"]["fingerprint"]
    ):
        raise ValueError("implementations disagree about a decision")
    records = {
        "history": _LEDGER + "\n" + ledger,
        "trace": canonical(data),
        "summary": _summary(plain),
        "mcp": canonical(tool),
    }
    return records, data, simple, followup["action"], timings


def questions():
    result = []
    for row in cases():
        records, data, simple, action, timings = _prepare(
            row["before"], row["after"], row["target"], row["unavailable"]
        )
        if row["status"] != data["after"] or not row["expected"] == simple == action:
            raise ValueError(f"author key disagrees with replay for {row['id']}")
        result.append(
            Question(
                row["id"],
                row["workflow"],
                row["target"],
                records,
                row["expected"],
                row["status"],
                action,
                simple,
                timings,
            )
        )
    counts = Counter((q.workflow, q.expected) for q in result)
    if len({q.key for q in result}) != 60 or len(counts) != 15 or set(counts.values()) != {4}:
        raise ValueError("unexpected schedule")
    return result


def _task(question, arm, rotation):
    options = ACTIONS[rotation:] + ACTIONS[:rotation]
    menu = "\n".join(f"{k} = {_DESCRIPTIONS[v]}" for k, v in zip(LETTERS, options, strict=True))
    text = (
        "<|im_start|>user\n"
        f"An earlier recommendation by {question.target} was supported. "
        "Which review step should the receiver take now?\n"
        "Use only the record below. A missing required source blocks a verdict. "
        "A receipt tracks all relevant active evidence, even when the verdict stays the same.\n"
        + question.records[arm]
        + "\n"
        + menu
        + "\nAnswer one letter only.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nAnswer:"
    )
    return Task(question.key, arm, rotation, options, text)


def schedule(questions):
    """Counterbalance menu and arm order without using labels to assign positions."""
    tasks = []
    for step in ROTATIONS:
        for index, question in enumerate(questions):
            rotation = (step + index) % len(ACTIONS)
            # Offset sequence balances first arms within both menus and passes.
            start = (index + 2 * step + step // 2) % len(ARMS)
            tasks.extend(_task(question, arm, rotation) for arm in ARMS[start:] + ARMS[:start])
    return tasks
