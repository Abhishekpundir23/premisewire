"""Small synthetic GitHub Actions histories for an offline pilot walkthrough."""

from copy import deepcopy
from hashlib import sha256
from itertools import pairwise

from .github import capture_run

_REPOSITORY = "example/paintbox"
_WORKFLOW = 84025
_REQUIRED = ("Build", "Tests")

# Each observation lists the attempt, Build, Tests and optional Docs.
# Repeated observations in one attempt keep the job IDs. A dash omits a job.
_HISTORIES = (
    (
        (1, "success", "in_progress", "success"),
        (1, "success", "failure", "success"),
        (2, "-", "success", "-"),
    ),
    (
        (1, "success", "success", "in_progress"),
        (1, "success", "success", "failure"),
        (2, "success", "success", "success"),
    ),
    (
        (1, "success", "queued", "success"),
        (1, "success", "in_progress", "success"),
        (1, "success", "success", "success"),
    ),
    (
        (1, "success", "skipped", "in_progress"),
        (1, "success", "skipped", "success"),
        (2, "success", "success", "success"),
    ),
    (
        (1, "success", "success", "success"),
        (2, "timed_out", "cancelled", "success"),
        (3, "failure", "success", "success"),
    ),
    (
        (1, "success", "success", "success"),
        (2, "success", "in_progress", "success"),
        (2, "success", "cancelled", "success"),
    ),
    (
        (1, "in_progress", "failure", "success"),
        (1, "failure", "failure", "success"),
        (2, "success", "success", "success"),
    ),
    (
        (1, "success", "success", "success"),
        (2, "success", "failure", "success"),
        (3, "success", "success", "failure"),
    ),
    (
        (1, "in_progress", "queued", "success"),
        (1, "success", "queued", "success"),
        (1, "success", "timed_out", "success"),
    ),
)


def _capture(run_id, sha, workflow, attempt, *states):
    url = f"https://github.com/{_REPOSITORY}/actions/runs/{run_id}"
    jobs = []
    for index, (name, state) in enumerate(zip((*_REQUIRED, "Docs"), states, strict=True)):
        if state == "-":
            continue
        job_id = run_id * 100 + attempt * 10 + index
        pending = state in ("queued", "in_progress")
        jobs.append(
            {
                "name": name,
                "databaseId": job_id,
                "url": f"{url}/job/{job_id}",
                "status": state if pending else "completed",
                "conclusion": "" if pending else state,
            }
        )
    # Synthetic workflow rollup includes Docs and treats skips as neutral.
    if any(job["status"] != "completed" for job in jobs):
        conclusion = ""
    elif "failure" in states or "timed_out" in states:
        conclusion = "failure"
    elif "cancelled" in states:
        conclusion = "cancelled"
    else:
        conclusion = "success"
    export = {
        "databaseId": run_id,
        "headSha": sha,
        "workflowDatabaseId": workflow,
        "attempt": attempt,
        "url": f"{url}/attempts/{attempt}",
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
        "jobs": jobs,
    }
    return capture_run(export, sha, list(_REQUIRED))


def demo_plan() -> dict:
    """Return 18 linked comparisons and two deliberately mismatched identity pins."""
    cases = []
    histories = (*_HISTORIES, _HISTORIES[0][:2], _HISTORIES[1][:2])
    for group, history in enumerate(histories, 1):
        run_id = 7300000 + group
        sha = sha256(f"paintbox-{group}".encode()).hexdigest()[:40]
        workflow = _WORKFLOW + 1 if group == 10 else _WORKFLOW
        observations = (_capture(run_id, sha, workflow, *row) for row in history)
        for step, (before, after) in enumerate(pairwise(observations), 1):
            cases.append(
                {
                    "id": f"run-{group:02d}-{step}",
                    "run_id": run_id,
                    "sha": "0" * 40 if group == 11 else sha,
                    "before": deepcopy(before),
                    "after": after,
                }
            )
    return {
        "format": "premisewire/pilot-plan/1",
        "repository": _REPOSITORY,
        "workflow_id": _WORKFLOW,
        "required": list(_REQUIRED),
        "cases": cases,
    }
