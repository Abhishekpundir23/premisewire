"""Two reviewers of the same checkout build. No credentials or live actions."""

import argparse

from experiments.journal_comparison import references, study
from experiments.journal_comparison.cases import cases
from premisewire import Watch, canonical, compare_journals, render_comparison


def _steps(journal, goal):
    _, report = Watch.replay(journal, [goal], target=journal.pin)
    status = report["answers"][goal]["before"]
    index = {
        e.id: dict(id=e.id, kind=e.kind, value=e.value, evidence=e.evidence) for e in journal.events
    }
    steps = []
    for row in report["steps"]:
        if goal in row["changes"]:
            status = row["changes"][goal]["status"]
        steps.append(
            dict(kind=row["kind"], events=[index[k] for k in row["events"]], status=status)
        )
    return steps


def describe(case):
    ctx = (case.left, case.right, case.goal)
    pins = dict(left_target=case.left.pin, right_target=case.right.pin)
    report = compare_journals(*ctx, **pins)
    packet = canonical(report).encode()
    return dict(
        name=case.name,
        report=report,
        left=_steps(case.left, case.goal),
        right=_steps(case.right, case.goal),
        references=references(report),
        text=render_comparison(packet, *ctx, **pins),
        bytes=len(packet),
    )


def run():
    return dict(study=study(), cases=[describe(c) for c in cases()])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--json", action="store_true", help="compare all pairs and check the Node.js reader"
    )
    args = parser.parse_args()
    if args.json:
        print(canonical(run()))
    else:
        for c in cases():
            if c.name in (
                "visible_recovery",
                "gap_vs_recovery",
                "missing_correction",
                "forked_proof",
            ):
                print(describe(c)["text"])
                print()


if __name__ == "__main__":
    main()
