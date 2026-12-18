"""Synthetic review histories, independently labelled from raw job records."""

from dataclasses import dataclass
from hashlib import sha256
from itertools import pairwise

from premisewire import WireError, canonical
from premisewire.github import capture_run
from premisewire.observer import build_feed
from premisewire.review_interval import review_interval
from premisewire.run_patch import feed_patch, inspect_patch, restore_patch

_NAMES = (
    ("Build", "Compile", "Unit", "Smoke"),
    ("Bundle", "Package", "Lint", "Types"),
    ("Android", "iOS", "Import", "Export"),
    ("Linux", "Windows", "Storage", "Network"),
    ("Compiler", "Parser", "Fixture", "Schema"),
    ("Backend", "Frontend", "Contract", "Browser"),
    ("Worker", "Gateway", "Integration", "Replay"),
)
_CONTROLS = (
    ("workflow", "skipped", "unresolved", "failed"),
    ("restored", "outage", "partial", "gapfailure"),
)


@dataclass(frozen=True)
class Case:
    key: str
    block: int
    split: str
    scenario: str
    feed: dict
    opening: dict
    grant: str
    truth: dict

    def impact(self) -> dict:
        """Reconstruct and inspect the verified suffix for an authorized review."""
        if self.grant != "both":
            raise WireError("interval inspection denied")
        case_id = self.feed["case"]
        base = build_feed(case_id=case_id, samples=self.feed["samples"][:1])
        packet = feed_patch(self.feed, since=self.opening)
        return inspect_patch(packet, base=base, case_id=case_id, expected=self.feed["digest"])


def _truth(exports: list, names: list[str]) -> dict:
    """Read only the raw exports. Outages break continuity even on an exact replay."""

    def status(run):
        if run is None:
            return "unknown"
        completed = {
            job["name"]: job["conclusion"]
            for job in run["jobs"]
            if job["status"] == "completed" and job["name"] in names
        }
        if any(value in ("failure", "timed_out") for value in completed.values()):
            return "no"
        return "yes" if all(completed.get(name) == "success" for name in names) else "unknown"

    def evidence(run):
        return run["attempt"], {
            (job["name"], job["databaseId"], job["conclusion"])
            for job in run["jobs"]
            if job["name"] in names and job["status"] == "completed"
        }

    answers = [status(run) for run in exports]
    attempts = [run["attempt"] for run in exports if run is not None]
    gap = any(b > a + 1 for a, b in pairwise(attempts))
    continuous = "unknown" if gap or "unknown" in answers else "yes"
    if "no" in answers:
        continuous = "no"
    citation = "unknown"
    if exports[-1] is not None:
        citation = "yes" if evidence(exports[0]) == evidence(exports[-1]) else "no"
    return dict(current=answers[-1], continuous=continuous, citation=citation)


def _history(block: int, slot: int, scenario: str, names: list[str]) -> list:
    run_id = 7400200 + block * 10 + slot
    sha = sha256(f"source-{run_id}".encode()).hexdigest()[:40]
    affected = (block + slot) % 2
    failure = "timed_out" if (block + slot // 2) % 2 else "failure"

    def run(step, result="success", *, pending=False):
        attempt = 1 + block * 13 + slot + step
        jobs = []
        for index, name in enumerate(names):
            state = result if index == affected else "success"
            if state != "missing":
                jobs.append(
                    dict(
                        name=name,
                        databaseId=run_id * 1000 + attempt * 10 + index,
                        status="in_progress" if state == "pending" else "completed",
                        conclusion=None if state == "pending" else state,
                    )
                )
        running = pending or result == "pending"
        outcome = "failure" if result == failure else "success"
        return dict(
            headSha=sha,
            databaseId=run_id,
            workflowDatabaseId=84044,
            attempt=attempt,
            url=f"https://github.com/example/paintbox/actions/runs/{run_id}/attempts/{attempt}",
            status="in_progress" if running else "completed",
            conclusion=None if running else outcome,
            jobs=jobs,
        )

    if slot < 4:
        length = 3 + (slot + block) % 4
        middle = 1 + (block + 2 * slot) % (length - 2)
        rows = [run(step) for step in range(length)]
        if scenario.startswith("recovered"):
            rows[middle] = run(middle, failure)
        return rows
    if scenario == "workflow":
        return [run(0, pending=True), run(0)]
    if scenario == "skipped":
        return [run(0), run(2)]
    if scenario == "unresolved":
        return [run(0), run(1, "pending")]
    if scenario == "failed":
        return [run(0), run(1, failure)]
    if scenario == "restored":
        return [run(0), None, run(0)]
    if scenario == "outage":
        return [run(0), None]
    if scenario == "partial":
        return [run(0), run(1, "missing")]
    if scenario == "gapfailure":
        return [run(0), None, run(2, failure)]
    if scenario == "revoked":
        return [run(0), run(1, failure), run(2)]
    raise ValueError(scenario)


def _case(block: int, slot: int, scenario: str) -> Case:
    group = _NAMES[block]
    names = [group[slot % 2], group[2 + slot // 2 % 2]]
    exports = _history(block, slot, scenario, names)
    key = sha256(f"interval/{block}/{scenario}".encode()).hexdigest()[:16]
    case_id = f"run-{exports[0]['databaseId']}"
    grant = "none" if scenario == "revoked" else "both"
    truth = _truth(exports, names) if grant == "both" else {}
    captures = [None if row is None else capture_run(row, row["headSha"], names) for row in exports]
    base = build_feed(case_id=case_id, samples=captures[:1])
    opening = dict(
        case=case_id, digest=base["digest"], revision=1, fingerprint=captures[0]["fingerprint"]
    )
    feed = build_feed(case_id=case_id, samples=captures)
    packet = feed_patch(feed, since=opening)
    digest = feed["digest"]
    restored = restore_patch(canonical(packet), base=base, case_id=case_id, expected=digest)
    if restored != feed or len(restored["samples"]) != len(exports):
        raise ValueError(f"history changed during patch round trip for {key}")
    decision = review_interval(
        restored, case_id=case_id, expected=digest, opening=opening, grant=grant
    )
    expected = {"action": "deny"}
    if grant == "both":
        expected = dict(
            action="checked", case=case_id, digest=digest, offset=1, revision=len(exports), **truth
        )
    if decision != expected:
        raise ValueError(f"interval decision disagrees with raw records for {key}")
    return Case(key, block, "test" if block else "dev", scenario, restored, opening, grant, truth)


def cases() -> tuple[Case, ...]:
    histories = []
    for block in range(len(_NAMES)):
        for slot in range(4):
            for variant in ("steady", "recovered"):
                histories.append(_case(block, slot, f"{variant}{slot + 1}"))
        controls = _CONTROLS[0 if block == 0 else (block - 1) % 2]
        for slot, scenario in enumerate((*controls, "revoked"), 4):
            histories.append(_case(block, slot, scenario))
    return tuple(histories)
