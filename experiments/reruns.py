"""Compare required-check verdicts with two ordinary offline CI readers."""

from collections import Counter
from functools import cache
from itertools import combinations, product

from premisewire import canonical
from premisewire.github import capture_run, compare_runs

_SHA = "a" * 40
_REQUIRED = ("Build", "Tests")
_PREVIOUS = ("success", "failure", "skipped")
_LATER = (*_PREVIOUS, "timed_out", "cancelled", "missing", "queued", "in_progress")
_PENDING = ("queued", "in_progress")
# Each row is (Build, Tests, optional Docs). One row pair represents one run.
_PROGRESS = (
    (("success", "success", "success"), ("success", "success", "success")),
    (("success", "success", "in_progress"), ("success", "success", "failure")),
    (("success", "missing", "in_progress"), ("success", "queued", "in_progress")),
    (("success", "queued", "success"), ("success", "in_progress", "success")),
    (("success", "in_progress", "success"), ("success", "skipped", "success")),
    (("success", "in_progress", "success"), ("success", "cancelled", "success")),
    (("success", "in_progress", "success"), ("success", "success", "success")),
    (("success", "in_progress", "success"), ("success", "failure", "success")),
    (("failure", "in_progress", "success"), ("failure", "success", "success")),
    (("in_progress", "in_progress", "success"), ("success", "success", "success")),
    (("in_progress", "in_progress", "success"), ("failure", "failure", "success")),
)


def _rollup(states):
    """Synthetic run-level convention only. Skipped jobs are neutral."""
    if any(state in _PENDING for state in states):
        return "in_progress", ""
    if any(state in ("failure", "timed_out") for state in states):
        return "completed", "failure"
    return "completed", "cancelled" if "cancelled" in states else "success"


def _export(attempt, states, previous=()):
    # Only the synthetic rollup consults an earlier result for an omitted job.
    effective = tuple(
        previous[i] if s == "missing" and previous else s for i, s in enumerate(states)
    )
    status, conclusion = _rollup(effective)
    jobs = [
        {
            "name": name,
            "databaseId": attempt * 100 + i,
            "status": state if state in _PENDING else "completed",
            "conclusion": "" if state in _PENDING else state,
        }
        for i, (name, state) in enumerate(zip((*_REQUIRED, "Docs"), states, strict=True))
        if state != "missing"
    ]
    return {
        "headSha": _SHA,
        "workflowDatabaseId": 17,
        "databaseId": 42,
        "attempt": attempt,
        "url": f"https://github.com/example/checkout/actions/runs/42/attempts/{attempt}",
        "status": status,
        "conclusion": conclusion,
        "jobs": list(reversed(jobs)) if attempt == 2 else jobs,
    }


def _expected(states):
    """Answer key from the generated required outcomes, before serialization."""
    required = states[:2]
    if "failure" in required or "timed_out" in required:
        return "refuted"
    return "supported" if required == ("success", "success") else "unknown"


def _signal(record):
    if record.get("status") == "completed":
        if record.get("conclusion") == "success":
            return 1
        if record.get("conclusion") in ("failure", "timed_out"):
            return -1
    return 0


def _verdict(signal):
    return {-1: "refuted", 0: "unknown", 1: "supported"}[signal]


def _named(run):
    """Strong baseline. Read only exact job names in this attempt."""
    jobs = {job["name"]: job for job in run["jobs"] if job["name"] in _REQUIRED}
    signals = {name: _signal(jobs.get(name, {})) for name in _REQUIRED}
    return jobs, signals, {name: row for name, row in jobs.items() if signals[name]}


def _smallest(before, after):
    """Directly substitute later signals into earlier ones and test each subset."""
    target = min(after.values())
    if min(before.values()) == target:
        return []
    for size in range(1, len(_REQUIRED) + 1):
        groups = []
        for group in combinations(_REQUIRED, size):
            trial = before | {name: after[name] for name in group}
            if min(trial.values()) == target:
                groups.append(list(group))
        if groups:
            return groups
    raise RuntimeError("all substitutions failed to recover the later verdict")


def _measure(earlier, later):
    old_run, old_capture, before = earlier
    new_run, new_capture, after = later
    old_jobs, old, old_facts = _named(old_run)
    new_jobs, new, new_facts = _named(new_run)
    if (_verdict(min(old.values())), _verdict(min(new.values()))) != (before, after):
        raise RuntimeError("named jobs disagree with generated outcomes")
    revisit = [name for name in _REQUIRED if old_jobs.get(name) != new_jobs.get(name)]
    unresolved = [name for name in _REQUIRED if new[name] == 0]
    current = old_run["attempt"] == new_run["attempt"] and old_facts == new_facts
    groups = _smallest(old, new)

    result = compare_runs(old_capture, new_capture, earlier_receipt=old_capture["receipt"])
    explanation = result["explanation"]
    if not (
        result["before"]["status"] == before
        and result["after"]["status"] == after
        and result["revisit"] == revisit
        and result["unresolved"] == unresolved
        and result["blockers"] == [name for name in _REQUIRED if new[name] < 0]
        and explanation["changed"] == [name for name in _REQUIRED if old[name] != new[name]]
        and result["receipt_current"] is current
        and result["verdict_changed"] is (before != after)
        and explanation["minimum"]
        and not explanation["truncated"]
        and explanation["total"] == len(groups)
        and explanation["sets"] == groups
    ):
        raise RuntimeError(f"disagreement for {old_run!r} -> {new_run!r}")

    rollup_before, rollup_after = _verdict(_signal(old_run)), _verdict(_signal(new_run))
    changed = before != after
    flagged = rollup_before != rollup_after
    return dict(
        cases=1,
        supported=after == "supported",
        refuted=after == "refuted",
        unknown=after == "unknown",
        verdict_changes=changed,
        stale_same_verdict=not current and not changed,
        revisit_count=len(revisit),
        current_with_revisit=current and bool(revisit),
        joint_changes=bool(groups) and len(groups[0]) > 1,
        alternative_groups=len(groups) > 1,
        rollup_wrong=rollup_after != after,
        rollup_false_support=rollup_after == "supported" and after != "supported",
        rollup_missed_changes=changed and not flagged,
        rollup_spurious_changes=flagged and not changed,
        previous_support_lost=before == "supported" and changed,
        rollup_retained_stale_support=before == rollup_after == "supported" and changed,
    )


def benchmark():
    @cache
    def observe(attempt, states, previous=()):
        run = _export(attempt, states, previous)
        return run, capture_run(run, _SHA, list(_REQUIRED)), _expected(states)

    reruns, controls, progress = Counter(), Counter(), Counter()
    for old in product(_PREVIOUS, repeat=2):
        earlier = observe(1, (*old, "success"))
        for new in product(_LATER, _LATER, ("success", "failure")):
            later = observe(2, new, old if "missing" in new else ())
            row = _measure(earlier, later)
            reruns.update(row)
            if new[-1] == "success" and set(old + new[:2]) <= {"success", "failure", "timed_out"}:
                controls.update(row)
    for old, new in _PROGRESS:
        progress.update(_measure(observe(1, old), observe(1, new)))
    return {"reruns": reruns, "decisive_subset": controls, "same_attempt": progress}


if __name__ == "__main__":
    print(canonical(benchmark()))
