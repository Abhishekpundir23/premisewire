"""Import trusted GitHub Actions exports and compare separate attempts offline."""

import re

from .model import Event, Policy, Rule, WireError
from .protocol import _hash, _Log, canonical, digest, render
from .receipt import receipt, verify
from .transition import explain_transition

_FORMAT = "premisewire/github-checks/1"
_GOAL = "checks.pass"
_REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+"
_PHASE = {"requested": 0, "pending": 0, "waiting": 0, "queued": 0, "in_progress": 1, "completed": 2}
_Case = tuple[Policy, tuple[Event, ...]]


def _compile(run: dict, sha: str, required: list[str]) -> _Case:
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha):
        raise WireError("expected the full lowercase commit SHA")
    if not isinstance(run, dict) or run.get("headSha") != sha:
        raise WireError("run does not match the pinned commit")
    if any(type(run.get(k)) is not int or run[k] <= 0 for k in ("databaseId", "attempt")):
        raise WireError("expected a positive run ID and attempt")
    if (
        not isinstance(required, list)
        or not 1 <= len(required) <= 16
        or any(
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 160
            or not name.isprintable()
            for name in required
        )
        or len(set(required)) != len(required)
    ):
        raise WireError("expect 1–16 distinct required job names")
    jobs = run.get("jobs")
    if not isinstance(jobs, list) or any(
        not isinstance(j, dict) or not isinstance(j.get("name"), str) for j in jobs
    ):
        raise WireError("missing or malformed jobs array")
    required = sorted(required)
    scope = _hash([run["databaseId"], run["attempt"], required])[:20]
    sources = {}
    rules = []
    signals = []
    for i, name in enumerate(required, 1):
        actor = f"job{i}"
        atom = f"check.{i}.pass"
        sources[actor] = (atom,)
        rules.append(Rule(f"failed_{i}", "!checks.pass", ("!" + atom,)))
        matches = [j for j in jobs if j["name"] == name]
        if len(matches) > 1:
            raise WireError(f"ambiguous job name {name!r}")
        if not matches or matches[0].get("status") != "completed":
            continue
        job = matches[0]
        conclusion = job.get("conclusion")
        if conclusion not in ("success", "failure", "timed_out"):
            continue
        if type(job.get("databaseId")) is not int or job["databaseId"] <= 0:
            raise WireError("missing job identifier")
        literal = atom if conclusion == "success" else "!" + atom
        evidence = f"{name} | run {run['databaseId']} attempt {run['attempt']} job {job['databaseId']} | {conclusion}"
        signals.append((actor, literal, evidence))
    rules.append(Rule("all_pass", "checks.pass", tuple(v[0] for v in sources.values())))
    policy = Policy(f"gh.{sha}.{scope}", sources, tuple(rules))
    log = _Log(policy)
    for actor, literal, evidence in signals:
        log.issue(actor, "assert", literal, evidence)
    return policy, tuple(log.by_id.values())


def _source(case: _Case, required: list[str]) -> str:
    names = "".join(f"# check.{i}.pass = {name}\n" for i, name in enumerate(sorted(required), 1))
    return names + render(*case)


def from_run(run: dict, sha: str, required: list[str]) -> str:
    """Only exact named jobs from this commit count. Unknown outcomes abstain."""
    return _source(_compile(run, sha, required), required)


def _number(value: int, label: str) -> int:
    if type(value) is not int or not 0 < value < 2**53:
        raise WireError(f"expected a positive JSON-safe integer for {label}")
    return value


def _phase(row: dict) -> tuple[str, str | None]:
    status = row.get("status")
    outcome = row.get("conclusion")
    if not isinstance(status, str) or status not in _PHASE:
        raise WireError("unrecognized run or job status")
    if status == "completed":
        if not isinstance(outcome, str) or not re.fullmatch("[a-z][a-z0-9_]{0,63}", outcome):
            raise WireError("completed run or job requires a conclusion")
        return status, outcome
    if outcome not in (None, ""):
        raise WireError("unfinished run or job cannot have a conclusion")
    return status, None


def _capture(run: dict, sha: str, required: list[str]) -> tuple[dict, _Case]:
    if not isinstance(run, dict):
        raise WireError("expected an attempt export")
    run_id = _number(run.get("databaseId"), "run ID")
    attempt = _number(run.get("attempt"), "attempt")
    workflow_id = _number(run.get("workflowDatabaseId"), "workflow ID")
    url = run.get("url")
    path = rf"https://github\.com/({_REPO})/actions/runs/{run_id}/attempts/{attempt}"
    match = re.fullmatch(path, url) if isinstance(url, str) else None
    if not match or match[1].split("/")[1] in (".", ".."):
        raise WireError("expected the matching GitHub.com attempt URL, use gh run view --attempt")
    repository = match[1]
    status, conclusion = _phase(run)
    case = _compile(run, sha, required)
    saved = receipt(*case, _GOAL)
    # A partial rerun may omit a job. Never borrow its prior result.
    jobs = {
        name: {"id": None, "status": "missing", "conclusion": None, "state": "unknown"}
        for name in sorted(required)
    }
    by_name = {name: f"job{i}:1" for i, name in enumerate(jobs, 1)}
    states = {
        event.id: "refuted" if event.value.startswith("!") else "supported" for event in case[1]
    }
    seen = set()
    for row in run["jobs"]:
        job_id = _number(row.get("databaseId"), "job ID")
        if job_id in seen:
            raise WireError("duplicate job ID in attempt export")
        seen.add(job_id)
        name = row["name"]
        if name not in jobs:
            continue
        expected = f"https://github.com/{repository}/actions/runs/{run_id}/job/{job_id}"
        if "url" in row and row["url"] != expected:
            raise WireError("job URL does not match run and job ID")
        job_status, outcome = _phase(row)
        if status == "completed" and job_status != "completed":
            raise WireError("completed run has an unfinished required job")
        jobs[name] = {
            "id": job_id,
            "status": job_status,
            "conclusion": outcome,
            "state": states.get(by_name[name], "unknown"),
        }
    record = {
        "format": _FORMAT,
        "repository": repository,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "sha": sha,
        "attempt": attempt,
        "run_status": status,
        "run_conclusion": conclusion,
        "jobs": jobs,
        "status": saved["status"],
        "snapshot": digest(*case),
        "receipt": saved,
    }
    return {**record, "fingerprint": _hash(record)}, case


def capture_run(run: dict, sha: str, required: list[str]) -> dict:
    """Bind the selected checks and their receipt to an explicit workflow attempt."""
    return _capture(run, sha, required)[0]


def _restore(record: dict) -> tuple[dict, _Case]:
    """Rebuild from observations and reject any inconsistent derived fields."""
    if (
        not isinstance(record, dict)
        or record.get("format") != _FORMAT
        or not isinstance(record.get("jobs"), dict)
    ):
        raise WireError(f"expected a {_FORMAT} capture")
    try:
        path = (
            f"{record['repository']}/actions/runs/{record['run_id']}/attempts/{record['attempt']}"
        )
        run = {
            "url": "https://github.com/" + path,
            "headSha": record["sha"],
            "databaseId": record["run_id"],
            "workflowDatabaseId": record["workflow_id"],
            "attempt": record["attempt"],
            "status": record["run_status"],
            "conclusion": record["run_conclusion"],
            "jobs": [
                {
                    "name": name,
                    "databaseId": row["id"],
                    "status": row["status"],
                    "conclusion": row["conclusion"],
                }
                for name, row in record["jobs"].items()
                if row["status"] != "missing"
            ],
        }
        rebuilt, case = _capture(run, record["sha"], list(record["jobs"]))
        if canonical(rebuilt) != canonical(record):
            raise WireError("capture does not match the recomputed evidence and fingerprint")
        return rebuilt, case
    except WireError:
        raise
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise WireError("malformed GitHub checks capture") from exc


def from_capture(record: dict) -> str:
    """Revalidate a saved GitHub checks capture and render its selected checks."""
    rebuilt, case = _restore(record)
    return _source(case, list(rebuilt["jobs"]))


def _relation(old: dict, new: dict) -> str:
    for field in ("repository", "workflow_id", "run_id", "sha"):
        if old[field] != new[field]:
            raise WireError(f"different {field} across snapshots")
    if old["jobs"].keys() != new["jobs"].keys():
        raise WireError("different required jobs across snapshots")
    if new["attempt"] < old["attempt"]:
        raise WireError("attempt order is reversed")
    if new["attempt"] > old["attempt"]:
        prior_ids = {j["id"] for j in old["jobs"].values() if j["id"] is not None}
        if any(j["id"] in prior_ids for j in new["jobs"].values()):
            raise WireError("job ID reused across attempts, export each attempt separately")
        return "rerun"
    if old == new:
        return "replay"

    # Equal attempt numbers admit monotone progress, not a second execution.
    if old["run_status"] == "completed" or _PHASE[new["run_status"]] < _PHASE[old["run_status"]]:
        raise WireError("run regressed or changed after completion")
    for name, prior in old["jobs"].items():
        current = new["jobs"][name]
        if prior["status"] == "missing":
            continue
        if prior["id"] != current["id"]:
            raise WireError(f"job disappeared or changed identity within attempt: {name}")
        if prior["status"] == "completed" and prior != current:
            raise WireError(f"completed job changed within attempt: {name}")
        if _PHASE[current["status"]] < _PHASE[prior["status"]]:
            raise WireError(f"job regressed within attempt: {name}")
    return "update"


def compare_runs(before: dict, after: dict, *, earlier_receipt: dict | None = None) -> dict:
    """Compare two captures without merging policies or reusing earlier attempts."""
    old, prior = _restore(before)
    new, current = _restore(after)
    kind = _relation(old, new)
    if earlier_receipt is not None and not verify(*prior, _GOAL, earlier_receipt)["current"]:
        raise WireError("supplied receipt is stale for the earlier capture")
    # The relation check established the meaning of every numbered input.
    delta = explain_transition(prior, current, _GOAL, allow_renamed_session=True)
    jobs = new["jobs"]
    names = {f"check.{i}.pass": name for i, name in enumerate(jobs, 1)}
    groups = sorted(sorted(names[atom] for atom in group) for group in delta["sets"])
    return {
        "format": "premisewire/github-change/1",
        "kind": kind,
        "before": old,
        "after": new,
        "receipt_current": old["receipt"] == new["receipt"],
        "verdict_changed": old["status"] != new["status"],
        "revisit": [name for name in jobs if jobs[name] != old["jobs"][name]],
        "unresolved": [name for name, job in jobs.items() if job["state"] == "unknown"],
        "blockers": [name for name, job in jobs.items() if job["state"] == "refuted"],
        "explanation": {
            "changed": sorted(names[atom] for atom in delta["changed"]),
            "sets": groups,
            "total": delta["total"],
            "minimum": delta["minimum"],
            "truncated": delta["truncated"],
        },
    }


def verify_change(report: dict, *, before: str, after: str) -> dict:
    """Replay a received comparison against two independently trusted capture fingerprints."""
    if not all(
        isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin) for pin in (before, after)
    ):
        raise WireError("expected two capture fingerprints")
    if not isinstance(report, dict) or report.get("format") != "premisewire/github-change/1":
        raise WireError("expected a GitHub checks comparison")
    for key, pin in (("before", before), ("after", after)):
        if not isinstance(report.get(key), dict) or report[key].get("fingerprint") != pin:
            raise WireError(f"comparison does not match pinned {key} capture")
    rebuilt = compare_runs(report["before"], report["after"])
    try:
        matches = canonical(report) == canonical(rebuilt)
    except (TypeError, ValueError, RecursionError) as exc:
        raise WireError("malformed comparison") from exc
    if not matches:
        raise WireError("comparison differs from replay of the pinned captures")
    return rebuilt
