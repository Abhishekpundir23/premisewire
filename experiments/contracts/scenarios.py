"""Paired rule versions, synthetic histories and an independent answer table."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from integrations.opa.adapter import GOALS
from premisewire.observer import build_feed

from ..interval.corpus import cases
from ..policy_exchange.scenarios import decide, lookup

ROOT = Path(__file__).resolve().parents[2]
PINS = {
    "v1": {
        "wire": "7176b13d690f005d2b2b96ae18ca05fd51e9b94ed9e66b970a3328494ea144e2",
        "rego": "8e13d719496419bf72dcf9a2cd05e81b5c4d2a42d947df9f43011ab21e169188",
    },
    "v2": {
        "wire": "1298988fb37f3448098047ddaa9824d79593ff8a6027614c6e2f3712db1e6803",
        "rego": "8761a533c507906d7fb5ce4fda03f93dad5bda54463be5ad5c8a6a4aac3ac23b",
    },
}
RACES = ("rerun", "rule", "late", "missing", "withdraw", "at_use", "restored", "split")


def files():
    store = {}
    for v, pins in PINS.items():
        for engine, pin in pins.items():
            if engine == "wire":
                path = ROOT / "examples" / "policies" / f"release_{v}.pw"
            else:
                path = (
                    ROOT
                    / "integrations"
                    / "opa"
                    / ("release.rego" if v == "v1" else "release_v2.rego")
                )
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != pin:
                raise ValueError(f"example policy changed for {v} {engine}")
            store[pin] = raw
    return store


def statuses(facts, version):
    current, continuous, citation = (facts[k] for k in ("current", "continuous", "citation"))
    signs = {
        (False, False): "unknown",
        (False, True): "refuted",
        (True, False): "supported",
        (True, True): "conflict",
    }
    return [
        decide(facts, version),
        signs[current == "yes", continuous == "no"],
        signs[citation == "yes", citation == "no"],
        signs[current == "no", current == "yes"],
    ]


def fixture(raw, facts):
    """A table for offline replay without an OPA installation. Never report its timing."""
    pin = sha256(raw).hexdigest()
    version = next(v for v in PINS if pin == PINS[v]["rego"])
    return dict(zip(GOALS, statuses(facts, version), strict=True))


@dataclass(frozen=True)
class Trial:
    scenario: str
    version: str
    before: dict
    after: dict
    sent: dict
    live: dict
    expected: list


def approval(feed, opening, version):
    return dict(
        grant="both",
        case=feed["case"],
        expected=feed["digest"],
        opening=opening.copy(),
        reviewer="release-desk",
        epoch=1,
        contract=dict(**PINS[version], goals=list(GOALS)),
    )


def _trial(case, version, scenario):
    after = case.feed
    before = after
    if scenario == "rerun":
        # New attempts after the second pass preserve all four conclusions.
        before = build_feed(case_id=after["case"], samples=after["samples"][:2])
    sent = approval(before, case.opening, "v1" if scenario in ("rule", "late") else version)
    live = approval(after, case.opening, version)
    if scenario == "restored":
        live["epoch"] += 1
    if scenario == "split":
        for host in (sent, live):
            host["contract"]["wire"] = PINS["v1"]["wire"]
    old = statuses(
        lookup(before, case.opening), "v1" if scenario in ("rule", "late", "split") else version
    )
    expected = statuses(case.truth, version)
    if scenario in ("late", "rerun") and old != expected:
        raise ValueError("expected identical conclusions after the change")
    if scenario in ("split", "rule") and old[0] == expected[0]:
        raise ValueError("expected different review decisions")
    return Trial(scenario, version, before, after, sent, live, expected)


def plans():
    eligible = [c for c in cases() if c.grant == "both" and c.split == "test"]
    for case in eligible:
        for version in PINS:
            yield _trial(case, version, "aligned")
    # All current v2 deliveries are processed before delayed v1 arrivals.
    for case in eligible:
        if case.scenario == "steady1":
            for event in RACES:
                if event != "late":
                    yield _trial(case, "v2", event)
        if case.scenario == "recovered1":
            yield _trial(case, "v2", "late")
