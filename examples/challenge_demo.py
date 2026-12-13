"""Generate an offline replay of scoped challenges over a synthetic CI run."""

import json
from itertools import product
from pathlib import Path

from premisewire import canonical
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge, verify_challenge
from premisewire.challenge_binary import pack_challenge
from premisewire.github import capture_run
from premisewire.pilot_report import _integrity

_ROOT = Path(__file__).parent


def _attempt(previous: dict, attempt: int, **states: str) -> dict:
    """Extend the synthetic parcel history with a full rerun or a job update."""
    run = previous["run_id"]
    path = f"https://github.com/{previous['repository']}/actions/runs/{run}"
    names = sorted(previous["jobs"])
    jobs = []
    for index, name in enumerate(names, 1):
        state = states.get(name, "success")
        pending = state in ("queued", "in_progress")
        jobs.append(
            dict(
                name=name,
                databaseId=2400 + 100 * attempt + index,
                status=state if pending else "completed",
                conclusion=None if pending else state,
            )
        )
    done = all(job["status"] == "completed" for job in jobs)
    result = "success" if all(job["conclusion"] == "success" for job in jobs) else "failure"
    export = dict(
        databaseId=run,
        headSha=previous["sha"],
        workflowDatabaseId=previous["workflow_id"],
        attempt=attempt,
        url=f"{path}/attempts/{attempt}",
        status="completed" if done else "in_progress",
        conclusion=result if done else None,
        jobs=jobs,
    )
    return capture_run(export, previous["sha"], names)


def _history():
    before, after = (
        json.loads((_ROOT / "rerun" / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("before", "after")
    )
    return {
        "first": before,
        "partial": after,
        "passed": _attempt(after, 3),
        "repeat": _attempt(after, 4),
        "failed": _attempt(after, 5, **{"Contract tests": "failure", "Smoke tests": "timed_out"}),
        "queued": _attempt(after, 6, Package="queued"),
        "running": _attempt(after, 6, Package="in_progress"),
        "finished": _attempt(after, 6),
        "next": _attempt(after, 7),
    }


def _claims():
    for status, current in product((None, "supported", "refuted", "unknown"), (None, True, False)):
        if status is None and current is None:
            continue
        claim = {}
        if status is not None:
            claim["status"] = status
        if current is not None:
            claim["receipt_current"] = current
        yield claim


def _bytes(value):
    return len(canonical(value).encode("utf-8"))


def _exchange(case_id, claim, before, after, later):
    request = plan_challenge(before, after, case_id=case_id, claim=claim)
    # The demo simulates an independent channel for the commitment and latest fingerprint.
    # Never copy a seal out of an incoming, untrusted request to establish trust.
    trusted_seal = challenge_seal(before, after, case_id=case_id, fields=sorted(claim))
    witness = answer_challenge(before, after, canonical(request))
    question, reply = pack_challenge(request), pack_challenge(witness)
    pins = {"same": after["fingerprint"], "newer": later["fingerprint"], "offline": None}
    results = {
        key: verify_challenge(
            before,
            canonical(request),
            canonical(witness),
            case_id=case_id,
            claim=claim,
            expected=trusted_seal,
            latest=pin,
        )
        for key, pin in pins.items()
    }
    return {
        "trusted_seal": trusted_seal,
        "request": request,
        "witness": witness,
        "results": results,
        "bytes": {
            "request": _bytes(request),
            "witness": _bytes(witness),
            "after": _bytes(after),
            "binary": len(question) + len(reply),
        },
        "hex": {"request": question.hex(), "witness": reply.hex()},
    }


def records():
    """Precompute each valid proposal and timing using the actual challenge protocol."""
    captures = _history()
    cases = {}
    for key, title, history, initial in (
        (
            "failure",
            "Two tests fail",
            ("repeat", "failed", "queued"),
            dict(status="supported", receipt_current=True),
        ),
        ("repeat", "Another clean run", ("passed", "repeat", "failed"), dict(receipt_current=True)),
        ("partial", "Package missing", ("first", "partial", "passed"), dict(status="supported")),
        (
            "start",
            "Package starts",
            ("queued", "running", "finished"),
            dict(status="unknown", receipt_current=False),
        ),
        (
            "finish",
            "Package passes",
            ("running", "finished", "next"),
            dict(status="unknown", receipt_current=True),
        ),
    ):
        before, after, later = (captures[name] for name in history)
        cases[key] = dict(
            title=title,
            history=list(history),
            initial=initial,
            exchanges=[_exchange(key, claim, before, after, later) for claim in _claims()],
        )
    return {"captures": captures, "cases": cases, "order": list(cases)}


def render():
    template = (_ROOT / "challenge_demo.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        template = template.replace(f"__{tag.upper()}_HASH__", _integrity(template, tag))
    return template.replace("__RECORDS__", canonical(records()).replace("<", "\\u003c"))


if __name__ == "__main__":
    print(render())
