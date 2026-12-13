"""Replay the synthetic pilot against a fixed key and two deliberately weak readers.

Run python -m experiments.pilot [--details]. No human reviews or times are
supplied. Reusing a prior decision and trusting the whole workflow supply
controlled errors for the disagreement report. Only the fixture key is used
as a reference when scoring readers.
"""

import argparse
import json

from premisewire.pilot import freeze_pilot, pilot_report, pilot_sheet, review_template
from premisewire.pilot_demo import demo_plan

# Required-job outcomes at A, B and C. The last two columns say whether
# the earlier receipt is still current across A -> B and B -> C respectively.
# Changes to the attempt or to any decisive named observation expire it.
_KEY = (
    ("unknown", "refuted", "unknown", False, False),
    ("supported", "supported", "supported", True, False),
    ("unknown", "unknown", "supported", True, False),
    ("unknown", "unknown", "supported", True, False),
    ("supported", "refuted", "refuted", False, False),
    ("supported", "unknown", "unknown", False, True),
    ("refuted", "refuted", "supported", False, False),
    ("supported", "refuted", "supported", False, False),
    ("unknown", "unknown", "refuted", False, False),
)
_FLAGS = {"status": "review_status", "receipt_current": "review_receipt"}


def _answer(status, current):
    return dict(status=status, receipt_current=current)


def _workflow(record):
    return {"success": "supported", "failure": "refuted"}.get(record["run_conclusion"], "unknown")


def _proposals(plan):
    pairs = {c["id"]: c for c in plan["cases"]}
    proposals = {"reference": {}, "reuse_before": {}, "workflow": {}}
    for run, (a, b, c, ab, bc) in enumerate(_KEY, 1):
        for step, (old, new, current) in enumerate(((a, b, ab), (b, c, bc)), 1):
            key = f"run-{run:02d}-{step}"
            pair = pairs[key]
            first, last = _workflow(pair["before"]), _workflow(pair["after"])
            proposals["reference"][key] = _answer(new, current)
            proposals["reuse_before"][key] = _answer(old, True)
            # This shortcut assumes the old receipt holds if the workflow verdict holds.
            proposals["workflow"][key] = _answer(last, first == last)
    return proposals


def _score(answers, reference):
    """Each wrong pair counts once, even if both fields are incorrect."""
    return {
        "wrong_pairs": sum(row != reference[k] for k, row in answers.items()),
        "wrong_status": sum(row["status"] != reference[k]["status"] for k, row in answers.items()),
        "positive_predictions": sum(row["status"] == "supported" for row in answers.values()),
        "false_positives": sum(
            row["status"] == "supported" and reference[k]["status"] != "supported"
            for k, row in answers.items()
        ),
        "stale_called_current": sum(
            row["receipt_current"] and not reference[k]["receipt_current"]
            for k, row in answers.items()
        ),
        "current_called_stale": sum(
            not row["receipt_current"] and reference[k]["receipt_current"]
            for k, row in answers.items()
        ),
    }


def _disagreements(proposed, reference, flags):
    """Count reported field differences against the known errors in a proposal."""
    actual = {
        (k, flag) for k, fields in flags.items() for flag in fields if flag.startswith("review_")
    }
    expected = {
        (k, flag)
        for k in reference
        for field, flag in _FLAGS.items()
        if proposed[k][field] != reference[k][field]
    }
    return {
        "detected_fields": len(actual & expected),
        "missed_fields": len(expected - actual),
        "spurious_fields": len(actual - expected),
    }


def _scope(frozen, scope, proposals, details):
    options = dict(expected=frozen["digest"], scope=scope)
    sheet = pilot_sheet(frozen, **options)
    blank = pilot_report(frozen, **options)
    rows = {r["id"]: r for r in blank["rows"]}
    if rows.keys() != {r["id"] for r in sheet["cases"]}:
        raise ValueError("worksheet and report cover different cases")
    if any(r["before_status"] != proposals["reuse_before"][k]["status"] for k, r in rows.items()):
        raise ValueError("earlier verdict differs from the fixture key")
    summary = blank["summary"]
    counts = (
        "eligible",
        "excluded",
        "runs",
        "changed",
        "stale",
        "stale_same_status",
        "control_disagreements",
    )
    missing = (
        "status_labels",
        "receipt_labels",
        "timing_pairs",
        "baseline_median_us",
        "premisewire_median_us",
        "reduction_bps",
        "warnings",
    )
    result = {
        **{key: summary[key] for key in counts},
        "unlabelled": {key: summary[key] for key in missing},
        "outcomes": {
            status: sum(row["status"] == status for row in rows.values())
            for status in ("refuted", "supported", "unknown")
        },
    }
    answers = {
        "premisewire": {k: _answer(r["status"], r["receipt_current"]) for k, r in rows.items()},
        "application": {k: r["control"] for k, r in rows.items()},
    }
    flags = {}
    for method, candidates in proposals.items():
        reviews = review_template(sheet)
        for item in reviews["reviews"]:
            item.update(candidates[item["id"]])
        report = pilot_report(frozen, reviews=reviews, **options)
        flags[method] = {r["id"]: r["differences"] for r in report["rows"]}
        answers[method] = {key: candidates[key] for key in rows}
        if method == "reference":
            measures = (
                "status_labels",
                "status_matches",
                "receipt_labels",
                "receipt_matches",
                "positive_labels",
                "false_positives",
                "timing_pairs",
                "reduction_bps",
            )
            result["synthetic_key"] = {key: report["summary"][key] for key in measures}

    reference = answers.pop("reference")
    result["readers"] = {name: _score(data, reference) for name, data in answers.items()}
    result["disagreements"] = {
        name: _disagreements(proposals[name], reference, data) for name, data in flags.items()
    }
    if details:
        result["exclusions"] = blank["exclusions"]
        result["cases"] = [
            {
                "id": key,
                "split": row["split"],
                "reference": reference[key],
                "answers": {name: values[key] for name, values in answers.items()},
                "differences": {name: values[key] for name, values in flags.items()},
            }
            for key, row in rows.items()
        ]
    return result


def benchmark(*, details=False):
    plan = demo_plan()
    frozen = freeze_pilot(plan)
    proposals = _proposals(plan)
    return {
        "synthetic_only": True,
        "pilot": frozen["digest"],
        "scopes": {
            scope: _scope(frozen, scope, proposals, details and scope == "all")
            for scope in ("development", "holdout", "all")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include per-case synthetic results")
    print(json.dumps(benchmark(details=parser.parse_args().details), indent=2, sort_keys=True))
