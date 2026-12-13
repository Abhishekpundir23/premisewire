"""Generate a self-contained replay of late challenge replies and checked refreshes."""

from pathlib import Path

from examples.challenge_demo import _attempt, _claims, _history
from premisewire import canonical
from premisewire.challenge import answer_challenge, challenge_seal, plan_challenge, verify_challenge
from premisewire.challenge_binary import pack_challenge
from premisewire.pilot_demo import demo_plan
from premisewire.pilot_report import _integrity
from premisewire.refresh import pack_refresh, refresh_challenge, refresh_seal, verify_refresh


def _scenes():
    history = _history()
    queued, passed, next_run = (history[k] for k in ("queued", "finished", "next"))
    pending = _attempt(queued, 6, **{"Contract tests": "queued", "Package": "queued"})
    broken = _attempt(queued, 6, **{"Contract tests": "failure"})
    first_failure = _attempt(queued, 6, **{"Contract tests": "failure", "Package": "queued"})
    yield (
        "pass",
        "The last check passes",
        ("Two jobs queued", "Contract tests pass", "Package passes"),
        (pending, queued, passed, next_run),
        dict(status="supported", receipt_current=True),
    )
    yield (
        "failure",
        "A failure persists",
        ("Two jobs queued", "Contract tests fail", "Package passes"),
        (pending, first_failure, broken, next_run),
        dict(status="supported", receipt_current=False),
    )
    # An optional job finishes at B. The required checks pass again on the rerun at C.
    demo = {case["id"]: case for case in demo_plan()["cases"]}
    old, rerun = demo["run-02-1"], demo["run-02-2"]
    yield (
        "citation",
        "Another clean run",
        ("Required jobs pass", "Optional job fails", "Required jobs pass again"),
        (old["before"], old["after"], rerun["after"], _attempt(rerun["after"], 3)),
        dict(status="supported", receipt_current=True),
    )
    yield (
        "reversal",
        "A new failure",
        ("Package queued", "Package passes", "Package fails on rerun"),
        (queued, passed, _attempt(passed, 7, Package="failure"), _attempt(passed, 8)),
        dict(status="refuted", receipt_current=False),
    )


def _exchange(case_id, claim, captures):
    a, b, c, d = captures
    # Simulate a separate observer with full captures. The verifier never takes
    # the expected seals from a received request, reply or refresh.
    scope = dict(case_id=case_id, fields=sorted(claim))
    expected = challenge_seal(a, b, **scope)
    renewal = refresh_seal(a, b, c, **scope)
    proposal = dict(case_id=case_id, claim=claim)
    request = plan_challenge(a, b, **proposal)
    reply = answer_challenge(a, b, request)
    earlier = verify_challenge(
        a, request, reply, **proposal, expected=expected, latest=b["fingerprint"]
    )
    late = verify_challenge(
        a, request, reply, **proposal, expected=expected, latest=c["fingerprint"]
    )
    packet = refresh_challenge(a, b, c, request)
    first, later = c["fingerprint"], d["fingerprint"]
    checks = {}
    for mode, opened, latest in (
        ("current", first, first),
        ("newer", first, later),
        ("offline", first, None),
        ("missing", None, first),
    ):
        result = verify_refresh(
            a,
            canonical(request),
            canonical(reply),
            canonical(packet),
            **proposal,
            expected=expected,
            renewal=renewal,
            opened=opened,
            latest=latest,
        )
        checks[mode] = dict(opened=opened, latest=latest, result=result)

    # Count the extra messages only. Both approaches already hold A.
    fresh = checks["current"]["result"]["exchange"]
    return dict(
        request=request,
        reply=reply,
        expected=expected,
        renewal=renewal,
        earlier=earlier,
        late=late,
        packet=packet,
        checks=checks,
        sizes=dict(
            refresh=len(pack_refresh(packet)),
            restart=len(pack_challenge(fresh["request"])) + len(pack_challenge(fresh["reply"])),
        ),
    )


def records():
    """Prepare every question and timing, including the withheld outcomes."""
    return [
        dict(
            key=key,
            title=title,
            events=list(events),
            captures=list(captures),
            initial=initial,
            exchanges=[_exchange(key, claim, captures) for claim in _claims()],
        )
        for key, title, events, captures, initial in _scenes()
    ]


def render():
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        page = page.replace(f"__{tag.upper()}_HASH__", _integrity(page, tag))
    return page.replace("__REFRESH_DATA__", canonical(records()).replace("<", "\\u003c"))


if __name__ == "__main__":
    print(render())
