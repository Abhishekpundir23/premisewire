"""Do archived model readings recover intermediate decisions as well as the final answer?"""

import argparse
from pathlib import Path

from premisewire import canonical, receipt, trace_changes
from premisewire.protocol import decode

from ..transfer.checkers import conventional
from ..transfer.score import score
from ..transfer.study import ORDERS, VERDICTS, schedule
from .scenarios import _compile


def _timeline(trial, labels):
    """Align both timelines by original report position, including skipped reports."""
    reports = trial.reports
    rows = [dict(row, gold=label) for row, label in zip(reports, labels, strict=True)]
    events = _compile(trial.policy, rows)
    trace = trace_changes(
        (trial.policy, ()), (trial.policy, events), trial.goal, order=[e.id for e in events]
    )
    status = trace["before"]
    steps = iter(trace["steps"])
    seen = 0
    previous = receipt(trial.policy, (), trial.goal)
    timeline = []
    for i, label in enumerate(labels, 1):
        if label == "unclear":
            change = "none"
        else:
            seen += 1
            step = next(steps)
            status, change = step["status"], step["change"]
        if status != conventional(trial.policy, reports[:i], labels[:i], trial.goal):
            raise ValueError("decision differs from dictionary replay")
        current = receipt(trial.policy, events[:seen], trial.goal)
        expected = "evidence" if previous["facts"] != current["facts"] else "none"
        if previous["status"] != current["status"]:
            expected = "verdict"
        if expected != change or status != current["status"]:
            raise ValueError("step differs from full receipt replay")
        previous = current
        timeline.append(dict(status=status, change=change))
    if next(steps, None) is not None or status != trace["after"]:
        raise ValueError("misaligned reports")
    return timeline


def _compare(trial, reading):
    if reading["case"] != trial.name or reading["replay"] != reading["conventional"]:
        raise ValueError("unexpected archive or checker disagreement")
    reference = _timeline(trial, trial.labels)
    verdict = reading["replay"]
    if reference[-1]["status"] != trial.expected:
        raise ValueError("answer key mismatch")
    actual = None
    if verdict in VERDICTS:
        actual = _timeline(trial, reading["labels"])
        if actual[-1]["status"] != verdict:
            raise ValueError("final decision differs from archive")
    return dict(
        case=trial.name,
        goal=trial.goal,
        reference=reference,
        actual=actual,
        extracted=verdict,
        direct=reading["direct"],
        labels_correct=reading["all_labels_correct"],
    )


def _summarize(rows):
    answered = [row for row in rows if row["actual"] is not None]
    final = [
        row for row in answered if row["actual"][-1]["status"] == row["reference"][-1]["status"]
    ]

    def pairs(row):
        return zip(row["reference"], row["actual"], strict=True)

    exact = [row for row in final if all(a["status"] == b["status"] for a, b in pairs(row))]
    return dict(
        cases=len(rows),
        answered=len(answered),
        invalid=sum(r["extracted"] == "invalid" for r in rows),
        abstained=sum(r["extracted"] == "abstain" for r in rows),
        direct_final=sum(r["direct"] == r["reference"][-1]["status"] for r in rows),
        extracted_final=len(final),
        every_verdict=len(exact),
        every_verdict_and_change=sum(r["actual"] == r["reference"] for r in exact),
        all_labels=sum(r["labels_correct"] for r in rows),
        final_correct_with_earlier_false_support=sum(
            any(a["status"] != "supported" and b["status"] == "supported" for a, b in pairs(r))
            for r in final
        ),
        checked_prefixes=sum(len(r["actual"]) for r in answered),
    )


def audit(path, *, details=False):
    archive = score(decode(path.read_bytes()))
    result = dict(model=archive["model"], study=archive["study"], orders={})
    for order in ORDERS:
        _, trials = schedule(order)
        rows = [_compare(t, r[order]) for t, r in zip(trials, archive["cases"], strict=True)]
        summary = _summarize(rows)
        if details:
            summary["rows"] = rows
        result["orders"][order] = summary
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include the aligned timelines")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "transfer"
    print(
        canonical(
            [audit(root / f"results-{m}.json", details=args.details) for m in ("0.6B", "1.7B")]
        )
    )


if __name__ == "__main__":
    main()
