"""Freeze a grouped release retrospective, collect independent labels and replay it offline."""

import re
from collections import defaultdict
from itertools import combinations

from .github import _REPO, _number, _relation, _restore, compare_runs
from .model import WireError
from .protocol import MAX_PACKET, NAME, _hash, canonical, decode

_PLAN = "premisewire/pilot-plan/1"
_FROZEN = "premisewire/pilot/1"
_SHEET = "premisewire/pilot-sheet/1"
_REVIEWS = "premisewire/pilot-reviews/1"
_REPORT = "premisewire/pilot-report/1"
_SCOPES = ("development", "holdout", "all")
_FIELDS = ("status", "receipt_current", "baseline_ms", "premisewire_ms")
MAX_CASES = 30


def _object(value, keys, context):
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise WireError(f"expected exactly {', '.join(keys)} for {context}")


def _copy(value: dict) -> dict:
    """Take an isolated JSON snapshot before validation or hashing."""
    try:
        result = decode(canonical(value))
    except (ValueError, TypeError, RecursionError) as exc:
        raise WireError("invalid or oversized pilot data") from exc
    if not isinstance(result, dict):
        raise WireError("expected a pilot JSON object")
    return result


def _plan(value: dict) -> dict:
    plan = _copy(value)
    _object(plan, ("format", "repository", "workflow_id", "required", "cases"), "pilot plan")
    if plan["format"] != _PLAN:
        raise WireError(f"expected {_PLAN}")
    repo = plan["repository"]
    if (
        not isinstance(repo, str)
        or not re.fullmatch(_REPO, repo)
        or repo.split("/")[1] in (".", "..")
    ):
        raise WireError("expected a GitHub owner/repository")
    _number(plan["workflow_id"], "workflow ID")
    required = plan["required"]
    if (
        not isinstance(required, list)
        or not 1 <= len(required) <= 16
        or any(
            not isinstance(k, str) or not k.strip() or len(k) > 160 or not k.isprintable()
            for k in required
        )
        or len(set(required)) != len(required)
    ):
        raise WireError("expected 1–16 distinct required job names")
    plan["required"] = sorted(required)
    cases = plan["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise WireError(f"expected 1–{MAX_CASES} pilot cases")
    seen = set()
    for case in cases:
        _object(case, ("id", "run_id", "sha", "before", "after"), "pilot case")
        key = case["id"]
        if not isinstance(key, str) or not NAME.fullmatch(key) or key in seen:
            raise WireError("expected distinct lowercase case IDs")
        seen.add(key)
        _number(case["run_id"], "run ID")
        if not isinstance(case["sha"], str) or not re.fullmatch("[0-9a-f]{40}", case["sha"]):
            raise WireError("expected a pinned 40-character lowercase commit SHA")
    cases.sort(key=lambda case: case["id"])
    return plan


def _exclude(plan, case):
    # A bad capture stays in the denominator. Structural errors in the plan
    # itself have no reliable case identity and are rejected by _plan instead.
    for side in ("before", "after"):
        try:
            capture, _ = _restore(case[side])
        except WireError:
            return f"Invalid {side} capture or fingerprint"
        for field, source in (
            ("repository", plan),
            ("workflow_id", plan),
            ("run_id", case),
            ("sha", case),
        ):
            if capture[field] != source[field]:
                return f"{side.capitalize()} capture differs from pinned {field}"
        if sorted(capture["jobs"]) != plan["required"]:
            return f"{side.capitalize()} capture covers different required jobs"
    try:
        kind = _relation(case["before"], case["after"])
    except WireError as exc:
        return f"Incompatible observations. {exc}"
    if kind == "replay":
        return "Repeated observation without a change"
    return None


def _consistent(group) -> bool:
    """Every pair of observations must fit one run history, even across cases."""
    observations = {r["fingerprint"]: r for case in group for r in (case["before"], case["after"])}
    for a, b in combinations(observations.values(), 2):
        try:
            _relation(a, b)
        except WireError:
            try:
                _relation(b, a)
            except WireError:
                return False
    return True


def _job_conflicts(groups):
    # A job occurrence cannot belong to two runs in the same repository.
    # Exclude both sides of ambiguous ownership before drawing a holdout.
    owners = defaultdict(set)
    for run_id, cases in groups.items():
        for case in cases:
            for capture in (case["before"], case["after"]):
                for name, job in capture["jobs"].items():
                    if job["id"] is not None:
                        owners[job["id"]].add((run_id, capture["attempt"], name))
    return {run_id for refs in owners.values() if len(refs) > 1 for run_id, _, _ in refs}


def freeze_pilot(plan: dict) -> dict:
    """Bind the selected captures, exclusions and run-level split before labelling."""
    plan = _plan(plan)
    groups = defaultdict(list)
    reasons = {}
    pairs = set()
    for case in plan["cases"]:
        key = case["id"]
        reason = _exclude(plan, case)
        if reason is None:
            pair = frozenset((case["before"]["fingerprint"], case["after"]["fingerprint"]))
            if pair in pairs:
                reason = "Duplicate case for the same pair of captures"
            else:
                pairs.add(pair)
                groups[case["run_id"]].append(case)
        reasons[key] = reason

    eligible = []
    conflicts = _job_conflicts(groups)
    for run_id, group in groups.items():
        if run_id in conflicts:
            for case in group:
                reasons[case["id"]] = "A selected job ID has conflicting owners"
        elif _consistent(group):
            eligible.append(run_id)
        else:
            for case in group:
                reasons[case["id"]] = "Conflicting histories for the same workflow run"

    # Neither case order nor outcomes are inputs to the group ranking.
    def rank(run_id):
        return _hash(
            ["premisewire/pilot-split/1", plan["repository"], plan["workflow_id"], run_id]
        ), run_id

    count = (len(eligible) + 2) // 3 if len(eligible) >= 3 else 0
    held = set(sorted(eligible, key=rank)[:count])
    assignments = {
        case["id"]: dict(
            split="holdout" if case["run_id"] in held else "development",
            reason=reasons[case["id"]],
        )
        for case in plan["cases"]
    }
    data = dict(format=_FROZEN, plan=plan, assignments=assignments)
    result = data | {"digest": _hash(data)}
    if len(canonical(result).encode()) + 1 > MAX_PACKET:
        raise WireError("frozen pilot exceeds 8 MiB")
    return result


def _validated(frozen: dict, expected: str) -> dict:
    obj = _copy(frozen)
    _object(obj, ("format", "plan", "assignments", "digest"), "frozen pilot")
    if obj["format"] != _FROZEN or not isinstance(expected, str) or obj["digest"] != expected:
        raise WireError("pilot differs from the expected digest")
    rebuilt = freeze_pilot(obj["plan"])
    if canonical(obj) != canonical(rebuilt):
        raise WireError("pilot data or assignment differs from the frozen plan")
    return rebuilt


def _selected(frozen, scope):
    if scope not in _SCOPES:
        raise WireError("expected development, holdout or all")
    for case in frozen["plan"]["cases"]:
        info = frozen["assignments"][case["id"]]
        if scope == "all" or scope == info["split"]:
            yield case, info


def _header(frozen, scope):
    plan = frozen["plan"]
    return dict(
        pilot=frozen["digest"],
        scope=scope,
        **{k: plan[k] for k in ("repository", "workflow_id", "required")},
    )


def _observations(capture):
    # Explicit allowlist. No computed label, receipt, job state, workflow
    # conclusion, change classification or exclusion reason on the sheet.
    return dict(
        attempt=capture["attempt"],
        jobs={
            name: {k: job[k] for k in ("id", "status", "conclusion")}
            for name, job in capture["jobs"].items()
        },
    )


def pilot_sheet(frozen: dict, *, expected: str, scope: str = "development") -> dict:
    """Show only raw observations for eligible cases in the selected split."""
    frozen = _validated(frozen, expected)
    cases = [
        dict(
            id=case["id"],
            run_id=case["run_id"],
            sha=case["sha"],
            before=_observations(case["before"]),
            after=_observations(case["after"]),
        )
        for case, info in _selected(frozen, scope)
        if not info["reason"]
    ]
    return dict(format=_SHEET, **_header(frozen, scope), cases=cases)


def review_template(sheet: dict) -> dict:
    """Create an empty answer form. Missing fields are explicitly null."""
    if not isinstance(sheet, dict) or sheet.get("format") != _SHEET:
        raise WireError("expected a pilot sheet")
    try:
        return dict(
            format=_REVIEWS,
            pilot=sheet["pilot"],
            reviews=[dict(id=case["id"], **dict.fromkeys(_FIELDS)) for case in sheet["cases"]],
        )
    except (TypeError, KeyError) as exc:
        raise WireError("malformed pilot sheet") from exc


def _reviews(value, expected, ids):
    entries = {key: dict.fromkeys(_FIELDS) for key in ids}
    if value is None:
        return entries
    forms = value if isinstance(value, list) else [value]
    if not 1 <= len(forms) <= MAX_CASES:
        raise WireError("expected one or more review forms")
    rows = []
    for raw in forms:
        form = _copy(raw)
        _object(form, ("format", "pilot", "reviews"), "reviews")
        if (
            form["format"] != _REVIEWS
            or form["pilot"] != expected
            or not isinstance(form["reviews"], list)
        ):
            raise WireError("expected reviews for this frozen pilot")
        rows.extend(form["reviews"])
    seen = set()
    for row in rows:
        _object(row, ("id", *_FIELDS), "review row")
        key = row["id"]
        if not isinstance(key, str) or key not in entries or key in seen:
            raise WireError("duplicate, excluded or out-of-scope review ID")
        seen.add(key)
        if row["status"] not in (None, "supported", "refuted", "unknown"):
            raise WireError("expected supported, refuted, unknown or null")
        if row["receipt_current"] is not None and type(row["receipt_current"]) is not bool:
            raise WireError("expected boolean receipt_current or null")
        for field in ("baseline_ms", "premisewire_ms"):
            duration = row[field]
            if duration is not None and (
                type(duration) is not int or not 1 <= duration <= 86400000
            ):
                raise WireError(f"expected {field} as 1–86400000 integer milliseconds or null")
        entries[key] = {k: row[k] for k in _FIELDS}
    return entries


def _control(before, after):
    """Ordinary job-by-job application over validated captures, without derived fields."""

    def facts(record):
        return {
            name: (job["id"], job["conclusion"])
            for name, job in record["jobs"].items()
            if job["status"] == "completed"
            and job["conclusion"] in ("success", "failure", "timed_out")
        }

    old, new = facts(before), facts(after)
    if any(outcome != "success" for _, outcome in new.values()):
        status = "refuted"
    elif len(new) == len(after["jobs"]):
        status = "supported"
    else:
        status = "unknown"
    return dict(status=status, receipt_current=before["attempt"] == after["attempt"] and old == new)


def _row(case, split, review):
    a, b = case["before"], case["after"]
    change = compare_runs(a, b)
    status = change["after"]["status"]
    current = change["receipt_current"]
    control = _control(a, b)
    differences = []
    for source, labels in (("control", control), ("review", review)):
        if labels["status"] is not None and labels["status"] != status:
            differences.append(source + "_status")
        if labels["receipt_current"] is not None and labels["receipt_current"] != current:
            differences.append(source + "_receipt")
    return dict(
        id=case["id"],
        run_id=case["run_id"],
        sha=case["sha"],
        split=split,
        kind=change["kind"],
        before=a["attempt"],
        after=b["attempt"],
        before_status=change["before"]["status"],
        before_fingerprint=a["fingerprint"],
        after_fingerprint=b["fingerprint"],
        status=status,
        receipt_current=current,
        control=control,
        review=review,
        differences=differences,
        **{k: change[k] for k in ("revisit", "blockers", "unresolved")},
    )


def _median_us(values):
    ordered = sorted(values)
    n = len(ordered)
    return 500 * (ordered[(n - 1) // 2] + ordered[n // 2]) if n else None


def _summary(rows, excluded, holdout):
    n = len(rows)
    runs = len({r["run_id"] for r in rows})
    labels = [r for r in rows if r["review"]["status"] is not None]
    receipts = [r for r in rows if r["review"]["receipt_current"] is not None]
    positive = [r for r in labels if r["status"] == "supported"]
    timed = [
        r
        for r in rows
        if r["review"]["baseline_ms"] is not None and r["review"]["premisewire_ms"] is not None
    ]
    baseline = _median_us(r["review"]["baseline_ms"] for r in timed)
    assisted = _median_us(r["review"]["premisewire_ms"] for r in timed)
    reduction = (baseline - assisted) * 10000 // baseline if baseline else None
    warnings = []
    if not holdout:
        warnings.append("Fewer than three eligible runs. No holdout was assigned.")
    if runs < 3:
        warnings.append("This selection covers fewer than three distinct eligible runs.")
    if excluded:
        warnings.append("Excluded cases do not contribute to the comparison.")
    if not n:
        warnings.append("No eligible cases in this selection.")
    elif len(labels) < n or len(receipts) < n:
        warnings.append("Independent review labels are incomplete.")
    statuses = ("supported", "refuted", "unknown")
    coverage = {label: sum(r["status"] == label for r in rows) for label in statuses}
    missing = [label for label in statuses if not coverage[label]]
    if n and missing:
        warnings.append("This selection has no verdicts marked " + " or ".join(missing) + ".")
    if not positive:
        warnings.append("No independent labels for positive predictions.")
    if not timed:
        warnings.append("No paired timing observations.")
    elif len(timed) < n:
        warnings.append("Timing medians use complete pairs only.")
    if timed and len({r["run_id"] for r in timed}) < 3:
        warnings.append("Paired timings cover fewer than three distinct runs.")
    return dict(
        eligible=n,
        coverage=coverage,
        excluded=excluded,
        runs=runs,
        changed=sum(r["before_status"] != r["status"] for r in rows),
        stale=sum(not r["receipt_current"] for r in rows),
        stale_same_status=sum(
            not r["receipt_current"] and r["before_status"] == r["status"] for r in rows
        ),
        control_disagreements=sum(
            any(k.startswith("control_") for k in r["differences"]) for r in rows
        ),
        status_labels=len(labels),
        status_matches=sum("review_status" not in r["differences"] for r in labels),
        receipt_labels=len(receipts),
        receipt_matches=sum("review_receipt" not in r["differences"] for r in receipts),
        positive_labels=len(positive),
        false_positives=sum("review_status" in r["differences"] for r in positive),
        timing_pairs=len(timed),
        baseline_median_us=baseline,
        premisewire_median_us=assisted,
        reduction_bps=reduction,
        warnings=warnings,
    )


def pilot_report(
    frozen: dict,
    *,
    expected: str,
    scope: str = "development",
    reviews: dict | list[dict] | None = None,
) -> dict:
    """Compare two readers with independent, optional observations."""
    frozen = _validated(frozen, expected)
    selected = list(_selected(frozen, scope))
    labels = _reviews(reviews, expected, [c["id"] for c, i in selected if not i["reason"]])
    rows = []
    exclusions = []
    for c, info in selected:
        if info["reason"]:
            exclusions.append(dict(id=c["id"], run_id=c["run_id"], **info))
        else:
            rows.append(_row(c, info["split"], labels[c["id"]]))
    held = any(i["split"] == "holdout" for i in frozen["assignments"].values())
    return dict(
        format=_REPORT,
        **_header(frozen, scope),
        rows=rows,
        exclusions=exclusions,
        summary=_summary(rows, len(exclusions), held),
    )


def replay_pilot_case(frozen: dict, case_id: str, *, expected: str) -> dict:
    """Reproduce an eligible case as a standard GitHub change, independent of labels."""
    checked = _validated(frozen, expected)
    for case, info in _selected(checked, "all"):
        if case["id"] == case_id:
            if info["reason"]:
                raise WireError("excluded case cannot be replayed")
            return compare_runs(case["before"], case["after"])
    raise WireError("unknown pilot case ID")


def verify_pilot_report(
    report: dict,
    frozen: dict,
    *,
    expected: str,
    scope: str = "development",
    reviews: dict | list[dict] | None = None,
) -> dict:
    """Check the full report against independent inputs and an explicit scope."""
    checked = pilot_report(frozen, expected=expected, scope=scope, reviews=reviews)
    if canonical(_copy(report)) != canonical(checked):
        raise WireError("pilot report differs from replay")
    return checked
