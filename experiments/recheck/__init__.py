"""Compare offline retention of a previously authorized note across release updates."""

from collections import Counter
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire.clarify import clarification_reply
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.recheck import assess_review
from premisewire.tracked import TrackedTurnStore

_FIELDS = {
    "status": ("status",),
    "receipt": ("receipt_current",),
    "both": ("receipt_current", "status"),
}


def _windows():
    cases = {c["id"]: c for c in demo_plan()["cases"]}
    histories = {}
    for i in range(1, 10):
        key = f"run-{i:02}"
        a, b = cases[key + "-1"], cases[key + "-2"]
        if a["after"] != b["before"]:
            raise ValueError("disconnected pilot history")
        history = [a["before"], a["after"], b["after"]]
        histories[key] = history
        for start, end in combinations((1, 2, 3), 2):
            yield f"{key}-{start}{end}", "ordinary", history[:end], start

    a, b, c = histories["run-02"]
    yield "offline", "outages", [a, b, None], 2
    yield "restored", "outages", [a, b, None, b], 2
    yield "replaced", "outages", [a, b, None, c], 2
    yield "after-recovery", "outages", [a, None, a, b], 3
    for scenario in ("status-only", "receipt-only", "revoked", "missing", "mismatch"):
        yield scenario, "permissions", [a, b, c], 2


def _access(scenario, select):
    grant = {"status-only": "status", "receipt-only": "receipt", "revoked": "none"}.get(
        scenario, "both"
    )
    if scenario == "missing":
        return grant, None
    if scenario == "mismatch":
        return grant, "receipt" if select == "status" else "status"
    return grant, select


def _facts(capture):
    """Independently derive decisive facts from the selected raw jobs."""
    return {
        name: (job["id"], job["conclusion"])
        for name, job in capture["jobs"].items()
        if job["status"] == "completed" and job["conclusion"] in ("success", "failure", "timed_out")
    }


def _observation(baseline, capture):
    if capture is None:
        return None
    facts = _facts(capture)
    status = "unknown"
    if any(outcome != "success" for _, outcome in facts.values()):
        status = "refuted"
    elif len(facts) == len(capture["jobs"]):
        status = "supported"
    current = baseline["attempt"] == capture["attempt"] and _facts(baseline) == facts
    return dict(status=status, receipt_current=current)


def _decision(action, reason, changed=()):
    return dict(action=action, reason=reason, changed=list(changed))


def _control(method, observations, select, grant, confirmed):
    if grant not in (select, "both"):
        return _decision("deny", "denied")
    if confirmed != select:
        return _decision("ask", "unconfirmed" if confirmed is None else "mismatch")
    first, latest = observations[0], observations[-1]
    if latest is None:
        return _decision("wait", "unavailable")
    if method == "every":
        return _decision("ask", "revision")
    if method in ("pass", "card"):
        # The shortcut needs access to status. A full card needs both fields.
        if grant == "receipt" or (method == "card" and grant != "both"):
            return _decision("ask", "limited")
        if first["status"] == latest["status"] == "supported":
            return _decision("retain", "passing")
        return _decision("ask", "not_passing")
    compared = observations[1:] if method == "jobs" else [latest]
    if None in compared:
        return _decision("ask", "interrupted")
    changed = [k for k in _FIELDS[select] if any(v[k] != first[k] for v in compared)]
    if changed:
        return _decision("ask", "changed", changed)
    return _decision("retain", "unchanged")


def _historical_note(store, samples, opening, select):
    """Close the synthetic opening turn before publishing a single later observation."""
    key = dict(session="desk", turn=select)
    first = samples[0]
    current = samples[opening["revision"] - 1]
    question = store.issue(
        **key,
        case_id=opening["case"],
        revision=opening["revision"],
        anchor="status",
        mode="direct",
        baseline=first["fingerprint"],
        observed=current["fingerprint"],
        grant="both",
        expires_at=200,
    )
    outcome = store.finish(
        clarification_reply(question, select),
        **key,
        confirmed=select,
        load=lambda: (first, current),
        latest=lambda: current["fingerprint"],
    )
    fields = _observation(first, current)
    if outcome != dict(outcome="answered", answer={k: fields[k] for k in _FIELDS[select]}):
        raise ValueError("opening note differs from the job-based reference")


def _replay(path, scenario, group, samples, start):
    store = TrackedTurnStore.create(path, clock=lambda: 100)
    observer = RunObserver(path)
    feed = build_feed(case_id=scenario, samples=samples)
    initial = build_feed(case_id=scenario, samples=samples[:start])
    observer.apply(initial, case_id=scenario, expected=initial["digest"])
    opening = observer.head(case_id=scenario)
    for select in _FIELDS:
        _historical_note(store, samples, opening, select)
    observer.apply(feed, case_id=scenario, expected=feed["digest"])
    observations = [_observation(samples[0], s) for s in samples]
    for select in _FIELDS:
        grant, confirmed = _access(scenario, select)
        config = dict(select=select, grant=grant, confirmed=confirmed)
        choices = {
            method: _control(method, observations[start - 1 :], **config)
            for method in ("every", "pass", "card", "endpoints", "jobs")
        }
        choices["checked"] = assess_review(
            feed,
            case_id=scenario,
            expected=feed["digest"],
            opening=opening,
            baseline=samples[0]["fingerprint"],
            **config,
        )
        if choices["jobs"] != choices["checked"]:
            raise ValueError(f"job reference disagreement for {scenario} and {select}")
        status = store.status(session="desk", turn=select)
        if status["state"] != "answered" or status["published_revision"] != len(samples):
            raise ValueError("historical decision changed or comparison target was lost")
        yield (
            f"{scenario}-{select}",
            dict(
                group=group,
                opening=start,
                target=len(samples),
                observations=observations,
                methods=choices,
                **config,
            ),
        )


def _score(totals, row):
    eligible = row["methods"]["jobs"]["action"] == "retain"
    totals["reviews"] += 1
    totals["eligible"] += int(eligible)
    totals["comparison_grants"] += int(row["grant"] in ("both", row["select"]))
    totals["fresh_answers"] += int("answer" in row["methods"]["checked"])
    first = row["observations"][row["opening"] - 1]
    latest = row["observations"][-1]
    requested = _FIELDS[row["select"]]
    for method, choice in row["methods"].items():
        action = choice["action"]
        retain = action == "retain"
        fields = _FIELDS["both"] if method == "card" else requested
        stale = [k for k in fields if retain and first[k] != latest[k]]
        totals["methods"].setdefault(method, Counter()).update(
            asks=action == "ask",
            waits=action == "wait",
            denials=action == "deny",
            retained=retain,
            eligible_withheld=eligible and not retain,
            avoidable_asks=eligible and action == "ask",
            unsafe_retained=retain and not eligible,
            stale_fields=len(stale),
            stale_requested=len(set(stale).intersection(requested)),
            extra_fields=len(set(fields).difference(requested)) if retain else 0,
        )


def benchmark(*, details=False):
    """Each row is one end-of-window review, with no new answer or follow-up submitted."""
    groups = {}
    rows = {}
    with TemporaryDirectory() as root:
        for scenario, group, samples, start in _windows():
            path = Path(root) / (scenario + ".db")
            scores = groups.setdefault(
                group, dict(reviews=0, eligible=0, comparison_grants=0, fresh_answers=0, methods={})
            )
            for key, row in _replay(path, scenario, group, samples, start):
                _score(scores, row)
                if details:
                    rows[key] = row
    return dict(groups=groups, details=rows) if details else dict(groups=groups)
