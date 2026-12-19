"""Saved review notes and paired policy updates on the held-out build histories."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256

from integrations.opa.adapter import GOALS
from premisewire.decision_table import compile_table, offer_table
from premisewire.observer import build_feed

from ..contracts.scenarios import PINS, fixture, statuses
from ..interval.corpus import cases
from ..tables import ARTIFACTS, artifacts, host

NOTES = [
    dict(id="review", goals=["review.required"]),
    dict(id="release", goals=["release.approved", "review.required"]),
    dict(id="citation", goals=["citation.reusable"]),
    dict(id="recovery", goals=["rerun.required", "release.approved"]),
]
ORDINARY = ("rule", "evidence", "source")
_EDIT = {
    "rego": "508e8ecd7ab141574ee231bcd0e32d5213fedbd9895fbb555b64928da53a70fc",
    "artifact": "96cda586d5d9ef8dfac719c73d0c00d2dbb8282698151f32338b0e095d7a028c",
}
VERSIONS = {pin: v for v, pin in ARTIFACTS.items()} | {_EDIT["artifact"]: "v1"}


def tables():
    """Approved offline examples. The third source appends one LF to v1."""
    store = artifacts(fixture)
    source = store[PINS["v1"]["rego"]]
    edited = compile_table(
        source + b"\n",
        rego_pin=_EDIT["rego"],
        goals=list(GOALS),
        evaluate=lambda raw, facts: fixture(raw[:-1], facts),
    )
    if sha256(edited).hexdigest() != _EDIT["artifact"]:
        raise ValueError("unapproved edited table")
    return {pin: store[pin] for pin in ARTIFACTS.values()} | {_EDIT["artifact"]: edited}


@dataclass(frozen=True)
class Trial:
    key: str
    scenario: str
    host: dict
    feed: dict
    stamp: bytes
    tables: dict
    before: dict
    after: dict
    at_use: bool


def _labels(facts, version):
    return dict(zip(GOALS, statuses(facts, version), strict=True))


def _trial(case, scenario, store):
    previous = case.feed
    truth = case.truth
    if scenario == "evidence":
        previous = build_feed(case_id=case.feed["case"], samples=case.feed["samples"][:1])
        # The opening is passing and cites its own job records.
        truth = dict(current="yes", continuous="yes", citation="yes")
    before = dict(host(case, "v1"), expected=previous["digest"])
    stamp = offer_table(lambda: before, lambda: previous, store.__getitem__)
    if type(stamp) is not bytes or len(stamp) != 32:
        raise ValueError("missing saved review")
    version = "v1" if scenario == "source" else "v2"
    after = dict(host(case, version), epoch=before["epoch"] + 1)
    if scenario == "source":
        after["table"].update(_EDIT)
    grant = "both"
    if scenario == "partial":
        grant = ("status", "receipt", "none")[(case.block - 1) % 3]
    authority = dict(
        grant=grant,
        before=before,
        after=after,
        prior_revision=len(previous["samples"]),
        notes=deepcopy(NOTES),
    )
    return Trial(
        key=f"b{case.block}-{case.scenario}-{scenario}",
        scenario=scenario,
        host=authority,
        feed=case.feed,
        stamp=stamp,
        tables=store,
        before=_labels(truth, "v1"),
        after=_labels(case.truth, version),
        at_use=scenario == "withdraw" and case.block > 3,
    )


def scenarios():
    store = tables()
    for case in cases():
        if case.split == "test" and case.grant == "both":
            for event in ORDINARY:
                yield _trial(case, event, store)
            if case.scenario == "steady1":
                for event in ("partial", "withdraw", "interrupt"):
                    yield _trial(case, event, store)
