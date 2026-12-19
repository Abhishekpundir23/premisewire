"""Trusted job lookup and paired sender/receiver snapshots for the policy comparison."""

from dataclasses import dataclass, replace
from itertools import pairwise

from premisewire.observer import build_feed

from ..interval.corpus import Case, cases


@dataclass(frozen=True)
class Desk:
    """Ground truth for a simulated desk. Apply its grant before reading evidence."""

    feed: dict
    opening: dict
    grant: str
    version: str
    truth: dict
    status: str


@dataclass(frozen=True)
class Trial:
    key: str
    scenario: str
    sent: Desk
    live: Desk


def _verdict(sample):
    if sample is None:
        return "unknown"
    outcomes = [
        job["conclusion"] if job["status"] == "completed" else None
        for job in sample["jobs"].values()
    ]
    if any(value in ("failure", "timed_out") for value in outcomes):
        return "no"
    return "yes" if outcomes and all(value == "success" for value in outcomes) else "unknown"


def _proof(sample):
    return sample["attempt"], {
        (name, job["id"], job["conclusion"])
        for name, job in sample["jobs"].items()
        if job["status"] == "completed" and job["conclusion"] in ("success", "failure", "timed_out")
    }


def lookup(feed: dict, opening: dict) -> dict:
    """Read trusted, already authorized rows. No derived verdicts or receipts are used."""
    offset = opening["revision"]
    if type(offset) is not int or not 1 <= offset <= len(feed["samples"]):
        raise ValueError("opening outside lookup history")
    samples = feed["samples"][offset - 1 :]
    verdicts = [_verdict(sample) for sample in samples]
    if verdicts[0] != "yes":
        raise ValueError("expected a passing opening")
    attempts = (sample["attempt"] for sample in samples if sample is not None)
    skipped = any(b > a + 1 for a, b in pairwise(attempts))
    continuous = "unknown" if skipped or "unknown" in verdicts else "yes"
    if "no" in verdicts:
        continuous = "no"
    citation = "unknown"
    if samples[-1] is not None:
        citation = "yes" if _proof(samples[0]) == _proof(samples[-1]) else "no"
    return dict(current=verdicts[-1], continuous=continuous, citation=citation)


def decide(truth: dict, version: str) -> str:
    """Application implementation of review.required, independent of the rule engines."""
    if version not in ("v1", "v2"):
        raise ValueError("unknown review policy")
    checks = [truth["continuous"]]
    if version == "v2":
        checks.append(truth["citation"])
    if "no" in checks:
        return "supported"
    return "refuted" if all(check == "yes" for check in checks) else "unknown"


def _desk(case: Case, version: str, *, prefix: int | None = None) -> Desk:
    feed = case.feed
    if prefix is not None:
        feed = build_feed(case_id=feed["case"], samples=feed["samples"][:prefix])
    truth = lookup(feed, case.opening)
    if prefix is None and truth != case.truth:
        raise ValueError("job lookup differs from raw export labels")
    return Desk(feed, case.opening, case.grant, version, truth, decide(truth, version))


def scenarios() -> list[Trial]:
    """Replay all 72 eligible test histories under each policy, then isolate delivery races."""
    records = [case for case in cases() if case.split == "test" and case.grant == "both"]
    trials = []
    for case in records:
        label = f"b{case.block}-{case.scenario}"
        old, new = _desk(case, "v1"), _desk(case, "v2")
        trials.append(Trial(f"{label}-v1", "aligned", old, old))
        trials.append(Trial(f"{label}-v2", "aligned", new, new))

    for case in records:
        label = f"b{case.block}-{case.scenario}"
        if case.scenario in ("steady1", "recovered1"):
            # A later attempt can preserve the answer. A policy change can too.
            live = _desk(case, "v1")
            trials.append(Trial(f"{label}-rerun", "rerun", _desk(case, "v1", prefix=1), live))
            trials.append(Trial(f"{label}-policy", "policy", live, _desk(case, "v2")))
        elif case.scenario in ("outage", "restored"):
            # The final observation either loses contact or restores the original jobs.
            prefix = len(case.feed["samples"]) - 1
            sent = _desk(case, "v2", prefix=prefix)
            trials.append(Trial(f"{label}-delay", case.scenario, sent, _desk(case, "v2")))
        elif case.scenario in ("steady2", "recovered2"):
            # Only the grant changes. The simulation labels remain private to the scorer.
            version = "v1" if case.block % 2 else "v2"
            grant = ("status", "receipt", "none")[(case.block - 1) % 3]
            desk = _desk(case, version)
            limited = replace(desk, grant=grant)
            if case.scenario == "steady2":
                trials.append(Trial(f"{label}-revoked", "revoked", desk, limited))
            else:
                trials.append(Trial(f"{label}-withheld", "withheld", limited, desk))
    return trials
