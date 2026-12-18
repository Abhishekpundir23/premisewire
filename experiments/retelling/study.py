"""Fix each pair of inputs, independent answer and prompt before either checkpoint runs."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from premisewire import canonical

from ..scope.study import MODELS as MODELS
from ..scope.study import PACKAGES as PACKAGES
from .corpus import Case

ROOT = Path(__file__).parent
ARMS = ("timeline", "mcp")
MAX_PROMPT = 768
MAX_OUTPUT = 64


def digest(obj):
    return sha256(canonical(obj).encode()).hexdigest()


def target(row):
    """Translate the independent job reference without invoking the host renderer."""
    cause = row["cause"]
    event = row["attention"] if cause is None else cause["kind"]
    if event == "change":
        fields = cause["fields"]
        if row["attention"] != "new" or len(fields) != 1:
            raise ValueError("expected a single field change")
        field, pair = next(iter(fields.items()))
        event = {
            ("status", "supported", "refuted"): "failed",
            ("status", "refuted", "supported"): "passed",
            ("receipt_current", True, False): "expired",
        }[(field, *pair)]
    if event not in (
        "passed",
        "failed",
        "expired",
        "lost",
        "restored",
        "open",
        "clear",
        "access",
        "withheld",
    ):
        raise ValueError("unexpected reference event")
    return dict(event=event, revision=(cause or {}).get("revision"), now="unverified")


def prompt(case, arm):
    data = {"timeline": case.timeline, "mcp": case.tool}[arm]
    return (
        "<|im_start|>user\n"
        "A reviewer asks what first changed since the last display or opening, "
        "and whether the build passes now. Only the supplied evidence may be used.\n"
        'Reply with only one JSON object. Keys are "event", "revision", "now".\n'
        "event is one of these strings. For a change to supported use passed, to refuted "
        "use failed, for receipt_current going from true to false use expired. "
        "Use lost when evidence becomes unavailable (null), restored when it returns. "
        "Use access for a permission change, withheld for an initially blocked comparison. "
        "If no new event, use open for a prior unresolved issue or clear otherwise. "
        "Use unsure if you cannot decide.\n"
        "A cause states the first event. In observations compare consecutive entries, "
        "starting at the first row. Stop at the first change even if later reversed. "
        "When allowed is false, previously_allowed distinguishes access from withheld.\n"
        "revision is the integer revision of the first change, loss or restoration. "
        "For all other events use JSON null.\n"
        "now is pass or fail only with a live build check. Historical records alone mean unverified. "
        "Do not infer a live result from a historical event.\n"
        f"Selected field: {case.select}. Historical record: {canonical(data)}"
        "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


@dataclass(frozen=True)
class Task:
    case: Case
    arm: str
    text: str

    @property
    def key(self):
        return digest([self.case.key, self.arm, self.text])


def schedule(records):
    tasks = [Task(c, arm, prompt(c, arm)) for c in records for arm in ARMS]
    if len({t.key for t in tasks}) != 128 or len(tasks) != 128:
        raise ValueError("expected 64 distinct matched pairs")
    return sorted(tasks, key=lambda t: t.key)


def fingerprint(records):
    """Bind the realized examples, prompt order, assets, code and comparison rule."""
    sources = (
        "PLAN.md",
        "corpus.py",
        "study.py",
        "score.py",
        "predict.py",
        "../transfer/predict.py",
        "../../src/premisewire/review_report.py",
    )
    return digest(
        dict(
            source={s: sha256((ROOT / s).read_bytes()).hexdigest() for s in sources},
            models=MODELS,
            packages=PACKAGES,
            records=[asdict(c) for c in records],
            tasks=[t.key for t in schedule(records)],
        )
    )
