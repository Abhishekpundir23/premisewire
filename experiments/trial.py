"""Exercise paired allocation and scoring on scripted decisions only.

Run python -m experiments.trial [--details]. A one-millisecond token marks a
populated duration field. No reviewer behaviour or elapsed time was observed.
"""

import argparse
from copy import deepcopy

from premisewire import canonical
from premisewire.pilot import freeze_pilot, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan
from premisewire.trial import (
    design_trial,
    response_template,
    trial_report,
    trial_task,
    verify_trial_report,
)

from .pilot import _proposals

_REVIEWERS = ("left", "right")
_METHODS = ("manual", "assisted")


def _allocation(tasks, key):
    """Cross-check the issued tasks against each other and the authored key."""
    runs = {}
    for pair in zip(*(t["cases"] for t in tasks), strict=True):
        first, second = pair
        if (first["id"], first["run_id"]) != (second["id"], second["run_id"]):
            raise ValueError("reviewers received different comparisons")
        methods = {row["method"]: row["suggestion"] for row in pair}
        if set(methods) != set(_METHODS) or methods["manual"] is not None:
            raise ValueError("expected one unaided and one assisted task per case")
        answer = key[first["id"]]
        if answer != {k: methods["assisted"][k] for k in answer}:
            raise ValueError("suggestion differs from the independent key")
        owner = tasks[0 if first["method"] == "manual" else 1]["reviewer"]
        if runs.setdefault(first["run_id"], owner) != owner:
            raise ValueError("reviewer switched methods during a run")
    for task in tasks:
        ids = [c["id"] for c in task["cases"]]
        if len(ids) != len(key) or set(ids) != set(key):
            raise ValueError("trial does not cover the fixture once per reviewer")
    return {name: list(runs.values()).count(name) for name in _REVIEWERS}


def _attempt(answer=None, *, timed=True):
    return dict(answer or dict(status=None, receipt_current=None), elapsed_ms=1 if timed else None)


def _inputs(tasks, template, proposals, scenario):
    key, prior = proposals["reference"], proposals["reuse_before"]
    reference = deepcopy(template)
    for item in reference["reviews"]:
        item.update(key[item["id"]])
    manual = {k: [_attempt(v)] for k, v in (key if scenario == "agreement" else prior).items()}
    assisted = {k: [_attempt(v)] for k, v in key.items()}
    if scenario == "attrition":
        # Missing reference, receipt-only reference and status-only reference.
        labels = {r["id"]: r for r in reference["reviews"]}
        reference["reviews"].remove(labels["run-02-2"])
        labels["run-04-1"]["status"] = None
        labels["run-05-2"]["receipt_current"] = None

        # Correct two wrong answers, revise a right one to wrong, repeat one unchanged.
        manual["run-01-1"].append(_attempt(key["run-01-1"]))
        manual["run-05-1"] = [_attempt(prior["run-05-1"], timed=False), _attempt(key["run-05-1"])]
        assisted["run-03-2"].append(_attempt(prior["run-03-2"]))
        assisted["run-03-1"].append(_attempt(key["run-03-1"]))
        # Skips, resumptions, an unanswered pair and two one-sided responses.
        manual["run-02-2"].insert(0, _attempt(timed=False))
        assisted["run-06-1"].insert(0, _attempt())
        manual["run-06-2"], assisted["run-06-2"] = [], [_attempt()]
        manual["run-02-1"], assisted["run-01-2"] = [_attempt()], []

    histories = {"manual": manual, "assisted": assisted}
    forms = [response_template(t) for t in tasks]
    for form, task in zip(forms, tasks, strict=True):
        for response, case in zip(form["responses"], task["cases"], strict=True):
            response["history"] = histories[case["method"]][case["id"]]
    return dict(reference=reference, responses=forms)


def _setup():
    plan = demo_plan()
    frozen = freeze_pilot(plan)
    options = dict(expected=frozen["digest"], scope="all")
    design = design_trial(frozen, reviewers=list(_REVIEWERS), **options)
    digest = design["digest"]
    tasks = [trial_task(frozen, design, expected=digest, reviewer=r) for r in _REVIEWERS]
    template = review_template(pilot_sheet(frozen, **options))
    proposals = _proposals(plan)
    return frozen, design, tasks, template, proposals


def demo_html():
    """Show the attrition example with an explicit label and no dummy times."""
    from premisewire.trial_report import render_report

    frozen, design, tasks, template, proposals = _setup()
    inputs = _inputs(tasks, template, proposals, "attrition")
    for form in inputs["responses"]:
        for row in form["responses"]:
            for attempt in row["history"]:
                attempt["elapsed_ms"] = None
    options = dict(expected=design["digest"], **inputs)
    report = trial_report(frozen, design, **options)
    verify_trial_report(report, frozen, design, **options)
    return render_report(report, scripted=True)


def benchmark(*, details=False):
    frozen, design, tasks, template, proposals = _setup()
    digest = design["digest"]
    result = {
        "scripted_only": True,
        "duration_placeholders": True,
        "design": digest,
        "manual_runs": _allocation(tasks, proposals["reference"]),
        "scenarios": {},
    }
    for name in ("agreement", "conflict", "attrition"):
        inputs = _inputs(tasks, template, proposals, name)
        report = trial_report(frozen, design, expected=digest, **inputs)
        verify_trial_report(report, frozen, design, expected=digest, **inputs)
        summary = report["summary"]
        if report["observed"] or any(
            summary[field] is not None
            for field in ("manual_median_us", "assisted_median_us", "reduction_bps")
        ):
            raise ValueError("scripted durations must not produce an estimate")
        result["scenarios"][name] = summary
        if details:
            result.setdefault("details", {})[name] = report["rows"]
    if details:
        result["order"] = design["order"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--demo", action="store_true", help="render the scripted attrition example as offline HTML"
    )
    mode.add_argument("--details", action="store_true", help="include allocations and scored cases")
    args = parser.parse_args()
    print(demo_html() if args.demo else canonical(benchmark(details=args.details)))
