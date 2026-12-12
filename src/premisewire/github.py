"""Translate one trusted 'gh run view' export into a case, offline."""

import re

from .model import Policy, Rule, WireError
from .protocol import _hash, _Log, render


def from_run(run: dict, sha: str, required: list[str]) -> str:
    """Only exact named jobs from this commit count. Unknown outcomes abstain."""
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
    names = "".join(f"# check.{i}.pass = {name}\n" for i, name in enumerate(required, 1))
    return names + render(policy, log.by_id.values())
