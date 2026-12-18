"""A synthetic release desk already has one checked historical answer at revision 2."""

from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture

CASE = "renewal"


def _sample(attempt, tests="success", docs="success", build="success"):
    # Docs affects workflow completion but is outside the two required checks.
    return _capture(7300430, "9" * 40, 84043, attempt, build, tests, docs)


START = _sample(1, tests="in_progress", docs="in_progress")
PASSED = _sample(1, docs="in_progress")
FINISHED = _sample(1)
FAILED = _sample(2, tests="failure")


def feed(*samples):
    return build_feed(case_id=CASE, samples=list(samples))


# Suffix, expected status advice, expected advice when also tracking the receipt,
# and the host's decision to authorize a new historical report. The latter is a
# separate question from whether today's release is ready.
CASES = {
    "finish": (
        [FINISHED],
        "retain",
        "retain",
        True,
        "The workflow completes. The two required job records stay the same.",
    ),
    "proof": (
        [_sample(2)],
        "retain",
        "ask",
        True,
        "Both jobs pass again under new IDs. The previous receipt has expired.",
    ),
    "failed": (
        [FAILED],
        "ask",
        "ask",
        True,
        "The tests fail on the next attempt. The earlier pass is still a historical fact.",
    ),
    "recovered": (
        [FAILED, _sample(3)],
        "ask",
        "ask",
        True,
        "The tests fail and pass again between reads. Matching endpoints hide the failure.",
    ),
    "outage": (
        [None],
        "wait",
        "wait",
        False,
        "The collector loses its view of the run. Both desks wait for evidence.",
    ),
    "restored": (
        [None, PASSED],
        "ask",
        "ask",
        True,
        "Evidence returns unchanged after an outage. Continuity still needs review.",
    ),
    "producer_revoked": (
        [FINISHED],
        "deny",
        "deny",
        False,
        "The build desk withdraws access while the required jobs stay the same.",
    ),
    "recipient_revoked": (
        [FINISHED],
        "deny",
        "deny",
        False,
        "The release desk withdraws access while the required jobs stay the same.",
    ),
    "wrong_cache": (
        [FINISHED],
        "retain",
        "retain",
        True,
        "The release desk saved a different history. It needs a fresh copy.",
    ),
    "lost_ack": (
        [FINISHED],
        "retain",
        "retain",
        True,
        "The first withdrawal reply is lost. The build desk retries the same notice.",
    ),
    "partial": (
        [_sample(2, build="-")],
        "ask",
        "ask",
        True,
        "A partial rerun reports only Tests. The earlier Build result cannot fill the gap.",
    ),
}


def timeline(target):
    """Read job records directly to obtain the expected changes and minimum row count."""
    result = []
    previous = PASSED
    for revision, sample in enumerate(target["samples"][1:], 2):
        if sample is None:
            result.append(
                dict(
                    revision=revision,
                    attempt=None,
                    status="unavailable",
                    run="unavailable",
                    proof_changed=False,
                    changed_jobs=[],
                )
            )
            continue
        jobs = sample["jobs"]
        results = [job["conclusion"] for job in jobs.values()]
        status = "unknown"
        if "failure" in results:
            status = "refuted"
        elif all(v == "success" for v in results):
            status = "supported"
        changed = sorted(k for k, v in jobs.items() if v != previous["jobs"][k])
        # In these fixtures all observed jobs at R2 and later are decisive.
        result.append(
            dict(
                revision=revision,
                attempt=sample["attempt"],
                status=status,
                run=sample["run_status"],
                proof_changed=bool(changed),
                changed_jobs=changed,
            )
        )
        previous = sample
    return result
