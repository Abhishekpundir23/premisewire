"""Run a two-reviewer comparison on a frozen release pilot.

Both reviewers get the same sequence. Within a workflow run, one sees only
the jobs and the other also gets the checked suggestion. They switch methods
between runs within each split. Only the operator receives both histories
and the reference.
"""

from collections import Counter, defaultdict
from itertools import zip_longest

from .github import compare_runs
from .model import WireError
from .pilot import (
    _copy,
    _header,
    _median_us,
    _object,
    _observations,
    _reviews,
    _selected,
    _validated,
)
from .protocol import NAME, _hash, canonical

_DESIGN = "premisewire/trial-design/1"
_TASK = "premisewire/trial-task/1"
_RESPONSES = "premisewire/trial-responses/1"
_REPORT = "premisewire/trial-report/1"
_METHODS = ("manual", "assisted")
_LABELS = ("status", "receipt_current")
MAX_ATTEMPTS = 10


def _order(groups, repository, workflow, split):
    """Balance run count first, then minimize case imbalance exactly.

    With at most 30 comparisons a small subset-sum table suffices. Ties
    prefer earlier indices in an outcome-independent ordering of the runs.
    """

    def rank(run):
        return _hash(["premisewire/trial-order/1", repository, workflow, run]), run

    runs = sorted(groups, key=rank)
    limit = (len(runs) + 1) // 2
    total = sum(map(len, groups.values()))
    states = {(0, 0): ()}
    for i, run in enumerate(runs):
        for (size, count), indices in list(states.items()):
            if size < limit:
                key = (size + 1, count + len(groups[run]))
                new = (*indices, i)
                states[key] = min(new, states.get(key, new))
    _, chosen = min(
        (abs(total - 2 * count), indices)
        for (size, count), indices in states.items()
        if size == limit
    )
    first = [run for i, run in enumerate(runs) if i in chosen]
    second = [run for i, run in enumerate(runs) if i not in chosen]
    # Reverse the opening method between splits. Group assignment for a
    # split is identical whether requested separately or together.
    for pair in zip_longest(first, second):
        for side, run in enumerate(pair):
            if run is not None:
                yield run, side ^ int(split == "holdout")


def _design(frozen, reviewers, scope):
    if (
        not isinstance(reviewers, (list, tuple))
        or len(reviewers) != 2
        or any(not isinstance(r, str) or not NAME.fullmatch(r) for r in reviewers)
        or reviewers[0] == reviewers[1]
    ):
        raise WireError("expected two distinct lowercase reviewer aliases")
    aliases = sorted(reviewers)
    grouped = {split: defaultdict(list) for split in ("development", "holdout")}
    for case, info in _selected(frozen, scope):
        if not info["reason"]:
            grouped[info["split"]][case["run_id"]].append(case["id"])
    header = _header(frozen, scope)
    order = []
    for split, groups in grouped.items():
        for run, index in _order(groups, header["repository"], header["workflow_id"], split):
            order.append(
                dict(
                    split=split,
                    run_id=run,
                    cases=groups[run],
                    manual=aliases[index],
                    assisted=aliases[1 - index],
                )
            )
    data = dict(format=_DESIGN, **header, reviewers=aliases, order=order)
    return data | dict(digest=_hash(data))


def design_trial(
    frozen: dict, *, expected: str, reviewers: list[str], scope: str = "development"
) -> dict:
    """Commit to the pilot, aliases and allocation before collecting answers."""
    return _design(_validated(frozen, expected), reviewers, scope)


def _checked(frozen, design, expected):
    data = _copy(design)
    if not isinstance(expected, str) or data.get("digest") != expected:
        raise WireError("trial differs from the expected design digest")
    pilot = _validated(frozen, data.get("pilot"))
    rebuilt = _design(pilot, data.get("reviewers"), data.get("scope"))
    if canonical(rebuilt) != canonical(data):
        raise WireError("trial design differs from replay")
    return pilot, rebuilt


def _task(frozen, design, reviewer):
    if reviewer not in design["reviewers"]:
        raise WireError("unknown trial reviewer")
    cases = {c["id"]: c for c in frozen["plan"]["cases"]}
    rows = []
    for group in design["order"]:
        method = "manual" if group["manual"] == reviewer else "assisted"
        for key in group["cases"]:
            c = cases[key]
            a, b = c["before"], c["after"]
            suggestion = None
            if method == "assisted":
                change = compare_runs(a, b)
                suggestion = dict(
                    status=change["after"]["status"],
                    **{
                        k: change[k]
                        for k in ("receipt_current", "revisit", "blockers", "unresolved")
                    },
                )
            rows.append(
                dict(
                    id=key,
                    run_id=c["run_id"],
                    sha=c["sha"],
                    before=_observations(a),
                    after=_observations(b),
                    method=method,
                    suggestion=suggestion,
                )
            )
    data = dict(
        format=_TASK,
        design=design["digest"],
        reviewer=reviewer,
        cases=rows,
        **{k: design[k] for k in ("scope", "repository", "workflow_id", "required")},
    )
    return data | dict(digest=_hash(data))


def trial_task(frozen: dict, design: dict, *, expected: str, reviewer: str) -> dict:
    """Issue one reviewer's observations without peer or reference labels."""
    return _task(*_checked(frozen, design, expected), reviewer)


def response_template(task: dict) -> dict:
    """Build a blank response envelope in the issued case order."""
    t = _copy(task)
    digest = t.pop("digest", None)
    if t.get("format") != _TASK or digest != _hash(t):
        raise WireError("expected an intact trial task")
    try:
        return dict(
            format=_RESPONSES,
            task=digest,
            design=t["design"],
            reviewer=t["reviewer"],
            responses=[dict(id=c["id"], history=[]) for c in t["cases"]],
        )
    except (KeyError, TypeError) as exc:
        raise WireError("malformed trial task") from exc


def _history(items):
    """Validate one ordered log. Skips cost time and cannot erase an answer."""
    if not isinstance(items, list) or len(items) > MAX_ATTEMPTS:
        raise WireError(f"expected at most {MAX_ATTEMPTS} attempts per case")
    last = (None, None)
    corrections = 0
    total = 0
    for item in items:
        _object(item, (*_LABELS, "elapsed_ms"), "trial attempt")
        answer = item["status"], item["receipt_current"]
        if answer == (None, None):
            if last[0] is not None:
                raise WireError("a skip cannot erase a submitted answer")
        elif answer[0] not in ("supported", "refuted", "unknown") or type(answer[1]) is not bool:
            raise WireError("expected a verdict and a boolean receipt, or two nulls to skip")
        else:
            corrections += int(last[0] is not None and last != answer)
            last = answer
        ms = item["elapsed_ms"]
        if ms is not None and (type(ms) is not int or not 1 <= ms <= 86400000):
            raise WireError("expected elapsed_ms in 1–86400000 or null")
        total = total + ms if total is not None and ms is not None else None
    return dict(
        attempts=len(items),
        corrections=corrections,
        status=last[0],
        receipt_current=last[1],
        elapsed_ms=total if last[0] is not None else None,
    )


def _collect(tasks, responses):
    forms = {}  # Omitted reviewer files count as unstarted throughout.
    if responses is not None:
        items = responses if isinstance(responses, list) else [responses]
        if not 1 <= len(items) <= 2:
            raise WireError("expected one or two trial response files")
        for raw in items:
            form = _copy(raw)
            alias = form.get("reviewer")
            if not isinstance(alias, str) or alias not in tasks or alias in forms:
                raise WireError("duplicate or unknown trial reviewer")
            forms[alias] = form
    answers = defaultdict(dict)
    for alias, task in tasks.items():
        blank = response_template(task)
        form = forms.get(alias, blank)
        _object(form, tuple(blank), "trial response file")
        if any(form[k] != blank[k] for k in ("format", "reviewer", "design", "task")):
            raise WireError("responses do not match the assigned trial task")
        records = form["responses"]
        if not isinstance(records, list) or len(records) != len(task["cases"]):
            raise WireError("responses must include every case, including unstarted cases")
        for i, (case, record) in enumerate(zip(task["cases"], records, strict=True), 1):
            _object(record, ("id", "history"), "trial response")
            if case["id"] != record["id"]:
                raise WireError("response case IDs must match the assigned order")
            answers[case["id"]][case["method"]] = dict(
                reviewer=alias, position=i, **_history(record["history"])
            )
    return answers, {alias: _hash(form) for alias, form in forms.items()}


def resume_responses(task: dict, resume: dict) -> dict:
    """Validate an interrupted browser session for the exact assigned task.

    The browser opens cases in order. A scorer can accept sparse answers
    from a script, but a browser resume must have a contiguous initial pass.
    """
    checked = _copy(task)
    prior = _copy(resume)
    if not isinstance(checked.get("reviewer"), str):
        raise WireError("expected a reviewer task")
    _collect({checked["reviewer"]: checked}, [prior])
    unstarted = False
    for row in prior["responses"]:
        if not row["history"]:
            unstarted = True
        elif unstarted:
            raise WireError("resumed attempts must follow the assigned case order")
    return prior


def _complete(answer):
    return all(answer[field] is not None for field in _LABELS)


def _row(key, group, sha, answers, reference):
    ref = {k: reference[k] for k in _LABELS}
    if any(reference[k] is not None for k in ("baseline_ms", "premisewire_ms")):
        raise WireError("trial reference labels must not supply timings")
    for answer in answers.values():
        answer["differences"] = (
            [k for k in _LABELS if answer[k] != ref[k]]
            if _complete(answer) and _complete(ref)
            else []
        )
    both = all(_complete(a) for a in answers.values())
    return dict(
        id=key,
        run_id=group["run_id"],
        sha=sha,
        split=group["split"],
        reference=ref,
        **answers,
        conflict=both and any(answers["manual"][k] != answers["assisted"][k] for k in _LABELS),
        timed=both and all(a["elapsed_ms"] is not None for a in answers.values()),
    )


def _stats(rows, method):
    assigned = [r[method] for r in rows]
    answered = [a for a in assigned if _complete(a)]
    scored = [r[method] for r in rows if _complete(r["reference"]) and _complete(r[method])]
    positive = [a for a in scored if a["status"] == "supported"]
    return dict(
        assigned=len(assigned),
        answered=len(answered),
        skipped=sum(a["attempts"] > 0 and not _complete(a) for a in assigned),
        unstarted=sum(a["attempts"] == 0 for a in assigned),
        corrected=sum(a["corrections"] > 0 for a in answered),
        timed=sum(a["elapsed_ms"] is not None for a in answered),
        scored=len(scored),
        errors=sum(bool(a["differences"]) for a in scored),
        status_errors=sum("status" in a["differences"] for a in scored),
        receipt_errors=sum("receipt_current" in a["differences"] for a in scored),
        positives=len(positive),
        false_positives=sum("status" in a["differences"] for a in positive),
    )


def _summary(rows, exclusions, observed):
    n = len(rows)
    runs = len({r["run_id"] for r in rows})
    labeled = [r for r in rows if _complete(r["reference"])]
    answered = [r for r in rows if all(_complete(r[k]) for k in _METHODS)]
    scored = [r for r in answered if _complete(r["reference"])]
    timed = [r for r in rows if r["timed"]]
    timing_runs = len({r["run_id"] for r in timed})
    manual, assisted = (
        _median_us(r[m]["elapsed_ms"] for r in timed) if observed else None for m in _METHODS
    )
    warnings = []
    if not n:
        warnings.append("No eligible cases in this scope.")
    if exclusions:
        warnings.append("Excluded cases are outside the comparison.")
    if runs < 3:
        warnings.append("Fewer than three eligible runs. Method order may dominate the result.")
    if len(labeled) < n:
        warnings.append("Missing or partial reference labels leave some answers unscored.")
    if len(answered) < n:
        warnings.append(
            "Some cases lack two answers. Method error counts can cover different cases."
        )
    if not observed:
        warnings.append("No attestation of observed sessions. Timing estimates are withheld.")
    if not timed:
        warnings.append("No complete timing pairs.")
    elif len(timed) < n:
        warnings.append("Timing uses complete pairs only. Missing times can bias the comparison.")
    if timed and timing_runs < 3:
        warnings.append("Paired durations cover fewer than three workflow runs.")
    # A speed difference between people can masquerade as a method effect
    # when one contributes more manual observations than the other.
    counts = Counter(r["manual"]["reviewer"] for r in timed)
    balanced = len(counts) == 2 and len(set(counts.values())) == 1
    if timed and len(counts) < 2:
        warnings.append(
            "Only one reviewer supplied the timed manual answers. Percentage change is withheld."
        )
    elif timed and not balanced:
        warnings.append(
            "Uneven timed workloads can confound reviewer speed with method. Percentage change is withheld."
        )
    return dict(
        eligible=n,
        runs=runs,
        reference_pairs=len(labeled),
        answer_pairs=len(answered),
        scored_pairs=len(scored),
        conflicts=sum(r["conflict"] for r in rows),
        timing_pairs=len(timed),
        timing_runs=timing_runs,
        manual_median_us=manual,
        assisted_median_us=assisted,
        reduction_bps=(manual - assisted) * 10000 // manual if manual and balanced else None,
        methods={m: _stats(rows, m) for m in _METHODS},
        paired_errors={m: sum(bool(r[m]["differences"]) for r in scored) for m in _METHODS},
        warnings=warnings,
    )


def trial_report(
    frozen: dict,
    design: dict,
    *,
    expected: str,
    responses: dict | list[dict] | None = None,
    reference: dict | list[dict] | None = None,
    observed: bool = False,
) -> dict:
    """Score the latest answers against separate reference labels.

    Only an explicit operator attestation enables timing estimates. Complete
    pairs include the cost of previous skips, resubmissions and corrections.
    """
    if type(observed) is not bool:
        raise WireError("observed must be a boolean")
    pilot, plan = _checked(frozen, design, expected)
    tasks = {a: _task(pilot, plan, a) for a in plan["reviewers"]}
    answers, files = _collect(tasks, responses)
    labels = _reviews(reference, plan["pilot"], answers)
    shas = {c["id"]: c["sha"] for c in pilot["plan"]["cases"]}
    rows = [
        _row(key, group, shas[key], answers[key], labels[key])
        for group in plan["order"]
        for key in group["cases"]
    ]
    exclusions = [
        dict(id=c["id"], run_id=c["run_id"], **info)
        for c, info in _selected(pilot, plan["scope"])
        if info["reason"]
    ]
    return dict(
        format=_REPORT,
        **_header(pilot, plan["scope"]),
        design=plan["digest"],
        reviewers=plan["reviewers"],
        observed=observed,
        response_digests=files,
        reference_digest=_hash(labels),
        summary=_summary(rows, exclusions, observed),
        rows=rows,
        exclusions=exclusions,
    )


def verify_trial_report(
    report: dict,
    frozen: dict,
    design: dict,
    *,
    expected: str,
    responses: dict | list[dict] | None = None,
    reference: dict | list[dict] | None = None,
    observed: bool = False,
) -> dict:
    """Rebuild the full report from the original response files and labels."""
    checked = trial_report(
        frozen,
        design,
        expected=expected,
        responses=responses,
        reference=reference,
        observed=observed,
    )
    if canonical(_copy(report)) != canonical(checked):
        raise WireError("trial report differs from replay")
    return checked
