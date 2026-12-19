"""Paired synthetic histories of changing evidence, policy and pending notes."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256

from integrations.opa.adapter import GOALS
from premisewire.decision_table import compile_table, offer_table
from premisewire.observer import build_feed

from ..contracts.scenarios import PINS, fixture, statuses
from ..interval.corpus import cases
from ..rollout.scenarios import NOTES
from ..tables import ARTIFACTS, artifacts, host

# Example v3 removes the continuity condition from release.approved only.
# Returning to "supported" must not erase an intervening "conflict".
_V3 = {
    "rego": "1af410792fba1e51aa0ed0277e401ac48a3fad76e57352a8cc42c75975f1ff84",
    "artifact": "87514f39b743237c4df74bec8d374c8cc70020ca36dd6f525a8aeec36c25b9f0",
}
VERSIONS = ("v1", "v1", "v2", "v3", "v1")


def _tables():
    store = artifacts(fixture)
    original = store[PINS["v1"]["rego"]]
    source = original.replace(
        b'status(row.current == "yes", row.continuous == "no")',
        b'status(row.current == "yes", row.current == "no")',
    )

    def latest(_, facts):
        result = fixture(original, facts)
        # The release and rerun questions now have opposite signs.
        result["release.approved"] = {
            "supported": "refuted",
            "refuted": "supported",
            "unknown": "unknown",
        }[result["rerun.required"]]
        return result

    table = compile_table(source, rego_pin=_V3["rego"], goals=list(GOALS), evaluate=latest)
    if sha256(table).hexdigest() != _V3["artifact"]:
        raise ValueError("unexpected latest-attempt policy")
    return {pin: store[pin] for pin in ARTIFACTS.values()} | {_V3["artifact"]: table}


def answers(facts, version):
    values = statuses(facts, "v1" if version == "v3" else version)
    result = dict(zip(GOALS, values, strict=True))
    if version == "v3":
        result["release.approved"] = {"yes": "supported", "no": "refuted", "unknown": "unknown"}[
            facts["current"]
        ]
    return result


@dataclass(frozen=True)
class Step:
    version: str
    host: dict
    feed: dict
    tables: dict
    stamp: bytes
    answers: dict

    def args(self):
        return lambda: self.host, lambda: self.feed, self.tables.__getitem__, lambda: self.stamp


@dataclass(frozen=True)
class History:
    key: str
    steps: tuple[Step, ...]


def _steps(case, tables):
    previous = None
    for epoch, version in enumerate(VERSIONS, 1):
        feed, truth = case.feed, case.truth
        if epoch == 1:
            feed = build_feed(case_id=feed["case"], samples=feed["samples"][:1])
            truth = dict(current="yes", continuous="yes", citation="yes")
        approval = host(case, "v1" if version == "v3" else version)
        approval.update(epoch=epoch, expected=feed["digest"])
        if version == "v3":
            approval["table"].update(_V3)
        authority = dict(grant="both", approval=approval, notes=deepcopy(NOTES), previous=previous)
        stamp = offer_table(lambda a=approval: a, lambda f=feed: f, tables.__getitem__)
        if type(stamp) is not bytes or len(stamp) != 32:
            raise ValueError("expected a full table stamp")
        yield Step(version, authority, feed, tables, stamp, answers(truth, version))
        previous = stamp.hex()


def histories():
    tables = _tables()
    for case in cases():
        if case.split == "test" and case.grant == "both":
            yield History(f"b{case.block}-{case.scenario}", tuple(_steps(case, tables)))
