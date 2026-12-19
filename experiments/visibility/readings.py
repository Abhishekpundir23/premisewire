"""Use the archived predictions only. Compare publishing after each original report,
after pairs of original reports, or only at the end. Skipped readings add no events.
"""

from collections import Counter
from pathlib import Path

from experiments.changes.scenarios import _compile
from experiments.transfer.checkers import conventional
from experiments.transfer.score import score
from experiments.transfer.study import ORDERS, VERDICTS, schedule
from experiments.visibility.reference import findings
from premisewire import canonical, receipt, trace_visibility
from premisewire.protocol import decode


def _evaluate(trial, labels, width):
    """Align publication by the original report index, including unclear readings."""
    rows = [dict(r, gold=label) for r, label in zip(trial.reports, labels, strict=True)]
    events = _compile(trial.policy, rows)
    bounds = []
    seen = 0
    expected = [receipt(trial.policy, (), trial.goal)]
    counts = []
    for i in range(0, len(rows), width):
        n = sum(label != "unclear" for label in labels[i : i + width])
        if n:
            bounds.append(dict(kind="commit", events=[e.id for e in events[seen : seen + n]]))
            seen += n
        counts.append(len(bounds))
        r = receipt(trial.policy, events[:seen], trial.goal)
        assert r["status"] == conventional(
            trial.policy, trial.reports[: i + width], labels[: i + width], trial.goal
        )
        expected.append(r)
    actual = trace_visibility(
        (trial.policy, ()), (trial.policy, events), trial.goal, boundaries=bounds
    )
    assert actual["findings"] == findings(expected)
    assert actual["after"] == expected[-1]["status"] and seen == len(events)
    states = [actual["before"], *(step["status"] for step in actual["steps"])]
    published = [states[n] for n in counts]
    assert published == [item["status"] for item in expected[1:]]
    return published, actual["findings"]


def _run(size, order, archive):
    _, trials = schedule(order)
    summary = Counter()
    modes = {k: Counter() for k in ("individual", "pairs", "final")}
    for trial, saved in zip(trials, archive["cases"], strict=True):
        row = saved[order]
        assert row["case"] == trial.name and row["replay"] == row["conventional"]
        summary["cases"] += 1
        summary["direct_final"] += int(row["direct"] == trial.expected)
        if row["replay"] not in VERDICTS:
            summary["invalid_or_abstained"] += 1
            continue
        correct = trial.expected == row["replay"]
        summary["extracted_final"] += int(correct)
        for mode, k in (("individual", 1), ("pairs", 2), ("final", len(trial.labels))):
            reference, key = _evaluate(trial, trial.labels, k)
            observed, answers = _evaluate(trial, row["labels"], k)
            assert reference[-1] == trial.expected and observed[-1] == row["replay"]
            if mode == "individual":
                each = (reference, observed)
            stops = [min(i + k, len(trial.labels)) - 1 for i in range(0, len(trial.labels), k)]
            assert reference == [each[0][i] for i in stops]
            assert observed == [each[1][i] for i in stops]
            alerts = any(
                g != "supported" and a == "supported"
                for g, a in zip(reference, observed, strict=True)
            )
            modes[mode].update(
                every_published_verdict=reference == observed,
                equal_findings=key == answers,
                false_support=alerts,
                correct_end_but_false_support=correct and alerts,
                equal_findings_but_different_verdicts=key == answers and reference != observed,
            )
    assert (
        summary["cases"] == 60
        and summary["extracted_final"] == modes["final"]["every_published_verdict"]
    )
    return dict(model=size, order=order, summary=summary, publications=modes)


def audit():
    if not __debug__:
        raise RuntimeError("Assertions required")
    results = []
    root = Path(__file__).resolve().parents[1] / "transfer"
    for size in ("0.6B", "1.7B"):
        archive = score(decode((root / f"results-{size}.json").read_bytes()))
        results.extend(_run(size, order, archive) for order in ORDERS)
    return results


if __name__ == "__main__":
    print(canonical(audit()))
