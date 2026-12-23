"""Synthetic review opened under a fixed series of independent display conditions."""

from dataclasses import dataclass
from hashlib import sha256

from examples.build_refresh_demo import SCENARIOS, create
from premisewire import canonical, read_build_publications, refresh_build_answer
from premisewire.protocol import decode

from ..build_explanation.cases import stamp
from ..journal.schedules import require

# The two jobs are Unit and Build, in that order.
POSITIONS = {"current": [1, 2], "corrected": [1, 1], "renewed": [1, 2], "gap": [None, None]}
OUTCOMES = {
    "current": ("before", "same", 1, 1),
    "corrected": ("together", "different", 1, 0),
    "renewed": ("before", "same", 1, 1),
    "gap": (None, "uncertain", 3, 1),
}
CONTROLS = ("different-generation", "disconnect", "replay")


def raw(value):
    return canonical(value).encode()


@dataclass
class Trial:
    name: str
    opening: dict
    closing: dict
    status: str

    @property
    def scenario(self):
        return self.name if self.name in SCENARIOS else "current"

    @property
    def contacts(self):
        return self.status not in ("withdrawn", "recaptured")

    def packet(self, inputs):
        current = None
        if self.status in ("current", "replaced"):
            relation, evidence, right, shared = OUTCOMES[self.name]
            current = dict(
                inputs["previous"],
                grant=stamp(self.opening["grant"]),
                answer=relation,
                updated=dict(verdict="same", evidence=evidence, left=1, right=right, shared=shared),
            )
        return dict(
            format="premisewire/build-refresh/1",
            bookmark=stamp(inputs["bookmark"]),
            opening=stamp(self.opening),
            closing=stamp(self.closing),
            status=self.status,
            current=current,
        )


def file_hashes(root):
    return {p: sha256(p.read_bytes()).digest() for p in root.rglob("*") if p.is_file()}


def prepare(root):
    def load(scenario, field):
        return decode((root / scenario / f"{field}.json").read_bytes())

    trials = []
    for name in SCENARIOS:
        create(root / name, name)
        state = load(name, "authority")
        status = {
            "current": "current",
            "withdrawn": "withdrawn",
            "recaptured": "recaptured",
            "missing": "unavailable",
            "swapped": "unavailable",
        }.get(name, "replaced")
        trials.append(Trial(name, state, state, status))

    def initial(field):
        return load("current", field)

    left = [initial(name) for name in ("start", "unit", "final")]
    inputs = dict(
        previous=initial("previous"),
        explanation=initial("explanation"),
        left=left,
        right=left[::2],
        expected=initial("context"),
        bookmark=initial("bookmark"),
    )
    state = initial("authority")
    denied = dict(state, generation=3, permission=None, grant=None)
    trials.append(Trial("withdraw-during", state, denied, "changed"))
    trials.append(Trial("generation-after", state, dict(state, generation=3), "changed"))
    trials.extend(Trial(name, state, state, "unavailable") for name in CONTROLS)
    return inputs, trials, initial("record")


def local(root, inputs, trial, metrics, *, cached=None):
    states = iter([trial.opening, trial.closing])
    args = raw(inputs["explanation"]), inputs["left"], inputs["right"]
    expected = inputs["expected"]

    def authority():
        metrics["reader_reads"] += 1
        return next(states)

    def lookup(permission):
        if cached is not None:
            original, record = cached
            metrics["cache_attempts"] += 1
            if permission != original:
                raise OSError("cached permission differs")
            metrics["cache_hits"] += 1
            return record
        metrics["journal_attempts"] += 1
        path = root / trial.scenario / "active.sqlite"
        return read_build_publications(path, *args, expected=expected, permission=permission)

    return refresh_build_answer(
        raw(inputs["previous"]),
        *args,
        expected=expected,
        bookmark=inputs["bookmark"],
        authority=authority,
        lookup=lookup,
    )


def score(metrics, actual, expected):
    current = actual["current"]
    if expected["current"] is None:
        key = "withheld" if current is None else "unsupported"
    elif current is None:
        key = "missed"
    else:
        require(current == expected["current"], "obsolete or incorrect answer")
        key = "correct"
    metrics[key] += 1
