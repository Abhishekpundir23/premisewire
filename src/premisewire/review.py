"""Read-only review of report interpretations, kept separate from event history."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import combinations

from ._review_solver import domains, solve
from .engine import _atom, _canonical_rules, _Graph, _graph, _propagate, _status
from .model import Event, Policy, WireError
from .protocol import NAME, _check_evidence, _hash, _Log

_FORMAT = "premisewire/review/1"
_ID = NAME.pattern + r":[1-9][0-9]{0,8}"
_READINGS = ("yes", "no", "unclear", "withdraw", "unresolved")
_REPORT_KEYS = {"id", "atom", "text", "reading", "ref"}


def _reading(row: dict) -> None:
    if row["reading"] not in _READINGS:
        raise WireError("expected yes, no, unclear, withdraw or unresolved")
    ref = row["ref"]
    if ref is not None and (
        row["reading"] != "withdraw"
        or not isinstance(ref, str)
        or not re.fullmatch(rf"(?:report|event):{_ID}", ref)
    ):
        raise WireError("only withdrawals take a target, qualified with report: or event:")


def _validate(log: _Log, proposal: dict, decisions: dict | None) -> tuple[str, dict]:
    if (
        not isinstance(proposal, dict)
        or proposal.keys() != {"format", "digest", "goal", "reports"}
        or proposal["format"] != _FORMAT
    ):
        raise WireError(f"expected {_FORMAT} with digest, goal and reports")
    if proposal["digest"] != log.digest():
        raise WireError("review digest does not match the evidence snapshot")
    reports = proposal["reports"]
    if not isinstance(reports, list) or not 1 <= len(reports) <= 32:
        raise WireError("expected 1–32 proposed reports")
    last = {}
    for row in reports:
        if (
            not isinstance(row, dict)
            or row.keys() != _REPORT_KEYS
            or not isinstance(row["id"], str)
            or not re.fullmatch(_ID, row["id"])
        ):
            raise WireError("expected id (writer:number), atom, text, reading and ref per report")
        writer, _, number = row["id"].partition(":")
        if int(number) <= last.get(writer, 0):
            raise WireError("report IDs must increase within each writer")
        last[writer] = int(number)
        if row["atom"] not in log.policy.sources.get(writer, ()):
            raise WireError(f"{writer} may not report that input")
        _check_evidence(row["text"])
        _reading(row)

    key = _hash(proposal)
    if decisions is None:
        return key, {}
    if (
        not isinstance(decisions, dict)
        or decisions.keys() != {"review_id", "choices"}
        or decisions["review_id"] != key
        or not isinstance(decisions["choices"], dict)
    ):
        raise WireError("expected choices bound to this proposal's review_id")
    choices = decisions["choices"]
    if choices.keys() - {r["id"] for r in reports}:
        raise WireError("unknown report ID in choices")
    for answer in choices.values():
        if not isinstance(answer, dict) or answer.keys() != {"reading", "ref"}:
            raise WireError("each choice requires reading and ref")
        _reading(answer)
    return key, choices


def _targets(log: _Log, reports: list[dict]) -> tuple[dict, dict, dict]:
    prior = defaultdict(list)
    texts, active, targets = {}, {}, {}
    for event in log.by_id.values():
        if event.kind == "assert" and event.id not in log.retired:
            ref = "event:" + event.id
            prior[event.agent, _atom(event.value)].append(ref)
            texts[ref], active[ref] = event.evidence, event.value
    for row in reports:
        rid = row["id"]
        earlier = prior[rid.partition(":")[0], row["atom"]]
        targets[rid] = earlier.copy()
        earlier.append("report:" + rid)
        texts["report:" + rid] = row["text"]
    return active, targets, {ref: texts[ref] for group in targets.values() for ref in group}


def _withdrawals(readings: dict, targets: dict) -> tuple[set[str], list[dict]]:
    """Check only the specified readings. Remaining targets can still be assertions."""
    nonassertions = {
        "report:" + rid
        for rid, row in readings.items()
        if row["reading"] in ("unclear", "withdraw")
    }
    reserved = set()
    issues = []
    for rid in targets:
        if rid not in readings or readings[rid]["reading"] != "withdraw":
            continue
        ref = readings[rid]["ref"]
        if ref is None:
            reason = "Choose the exact report or event to withdraw."
        elif ref not in targets[rid]:
            reason = "Choose an earlier report or active event by this writer on the same input."
        elif ref in reserved:
            reason = "This target has already been withdrawn."
        elif ref in nonassertions:
            reason = "The target must be a yes or no assertion."
        else:
            reserved.add(ref)
            continue
        issues.append({"id": rid, "message": reason})
    return reserved, issues


def _verdict(graph: _Graph, inputs: set[str], goal: str, literals: set[str]) -> str:
    states = {a: _status(a in literals, "!" + a in literals) for a in inputs}
    return _propagate(states, graph)[0][goal]


def _explain_change(original, choices, proposed, edited, preview):
    """Find a smallest set of edits reproducing a changed draft verdict.

    A trial can be internally inconsistent, for instance when a withdrawal
    refers to a skipped report. Such a trial cannot explain a valid preview.
    """
    if proposed is None or edited is None or proposed == edited:
        return None
    changed = [
        rid
        for rid, row in original.items()
        if rid in choices and any(choices[rid][field] != row[field] for field in ("reading", "ref"))
    ]
    remaining = 256
    for size in range(1, len(changed)):
        for group in combinations(changed, size):
            if not remaining:
                return {"reports": changed, "minimum": False}
            remaining -= 1
            trial = original | {rid: choices[rid] for rid in group}
            if preview(trial)[0] == edited:
                return {"reports": list(group), "minimum": True}
    return {"reports": changed, "minimum": True}


def _next(reports, pending, reserved, scores):
    # Prefer a sensitive input with fewer remaining reports. For a tie
    # within one input inspect the latest report first (it may be a correction).
    candidates = [
        row
        for row in reports
        if row["id"] in pending
        and "report:" + row["id"] not in reserved
        and scores.get(row["atom"])
    ]
    counts = Counter(row["atom"] for row in candidates)
    if not candidates:
        return None
    atom = min(counts, key=lambda a: (-scores[a], counts[a], a))
    return next(row["id"] for row in reversed(candidates) if row["atom"] == atom)


def review(
    policy: Policy, events: Iterable[Event], proposal: dict, *, decisions: dict | None = None
) -> dict:
    """Compare proposals and reviewer edits without issuing or exporting events.

    Only status refers to committed evidence. Possible outcomes assume every
    pending or deferred report may have any valid reading, even a withdrawal.
    """
    log = _Log(policy, events)
    graph = _graph(_canonical_rules(policy))
    inputs = {a for names in policy.sources.values() for a in names}
    goal = proposal.get("goal") if isinstance(proposal, dict) else None
    if not isinstance(goal, str) or goal not in inputs | graph.keys():
        raise WireError("expected a declared unsigned review goal")
    key, choices = _validate(log, proposal, decisions)
    reports = proposal["reports"]
    active, targets, texts = _targets(log, reports)
    original = {row["id"]: row for row in reports}

    def preview(readings):
        removed, issues = _withdrawals(readings, targets)
        if issues or any(r["reading"] == "unresolved" for r in readings.values()):
            return None, issues
        literals = {value for ref, value in active.items() if ref not in removed}
        for rid, row in readings.items():
            if row["reading"] in ("yes", "no") and "report:" + rid not in removed:
                sign = "!" if row["reading"] == "no" else ""
                literals.add(sign + original[rid]["atom"])
        return _verdict(graph, inputs, goal, literals), issues

    proposed, original_issues = preview(original)
    edited, issues = preview(original | choices)
    pending = [rid for rid in original if rid not in choices]
    unresolved = [
        rid for rid in original if rid in choices and choices[rid]["reading"] == "unresolved"
    ]
    reserved, invalid = _withdrawals(choices, targets)
    if invalid:
        mode, possible, scores = "exact", [], {}
    else:
        mode, possible, scores = solve(graph, goal, domains(active, reports, choices, reserved))
    return {
        "goal": goal,
        "snapshot": log.digest(),
        "review_id": key,
        "hypothetical": True,
        "status": _verdict(graph, inputs, goal, set(active.values())),
        "proposed": proposed,
        "proposed_issues": original_issues,
        "preview": edited,
        "change": _explain_change(original, choices, proposed, edited, preview),
        "issues": issues,
        "pending": pending,
        "unresolved": unresolved,
        "requires_assertion": [rid for rid in pending + unresolved if "report:" + rid in reserved],
        "possible": possible,
        "mode": mode,
        "settled": len(possible) == 1,
        "next": _next(reports, pending, reserved, scores) if len(possible) > 1 else None,
        "targets": targets,
        "target_text": texts,
        "target_literals": {ref: active[ref] for ref in texts if ref in active},
    }
