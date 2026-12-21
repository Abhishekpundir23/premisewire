"""Replay a decision brief without contacting a build service or authorizing an action."""

import argparse
from copy import deepcopy

from experiments.journal_brief import study
from experiments.journal_brief.cases import cases
from premisewire import WireError, canonical, decision_brief, render_brief, verify_brief


def describe(case):
    start, end, goal = case.opening, case.end, case.goal
    context = dict(since=start.pin, target=end.pin)
    packet = decision_brief(end, goal, **context)
    report = verify_brief(packet, end, goal, **context)

    def refused(data, target=end.pin):
        try:
            verify_brief(data, end, goal, since=start.pin, target=target)
        except WireError:
            return False
        raise RuntimeError("altered decision brief was accepted")

    wrong = deepcopy(report)
    if wrong["changes"]:
        wrong["changes"][0]["added"][0] = "alerts:1"
    else:
        wrong["first"] = 1
    attempts = dict(
        original=True,
        wrong_target=refused(packet, start.pin),
        swapped_reason=refused(canonical(wrong).encode()),
        hidden_gap=refused(canonical(dict(report, gaps=[])).encode()) if report["gaps"] else None,
    )
    by_id = {
        e.id: dict(id=e.id, kind=e.kind, value=e.value, evidence=e.evidence) for e in end.events
    }
    # Evidence text here comes from the trusted synthetic log. It is absent from the packet.
    steps = []
    status = report["before"]
    changes = {row["at"]: row["after"] for row in case.expected["changes"]}
    offset = len(start.boundaries)
    for at, group in enumerate(end.boundaries[offset:], 1):
        status = changes.get(at, status)
        steps.append(
            dict(kind=group["kind"], events=[by_id[k] for k in group["events"]], status=status)
        )
    return dict(
        name=case.name,
        source=case.source,
        opening_steps=offset,
        steps=steps,
        report=report,
        text=render_brief(packet, end, goal, **context),
        bytes=len(packet),
        attempts=attempts,
    )


def run():
    return dict(study=study(), cases=[describe(c) for c in cases()])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--json", action="store_true", help="include all synthetic reviews and Node checks"
    )
    args = parser.parse_args()
    if args.json:
        print(canonical(run()))
        return
    for case in cases():
        if case.end.receiver == "checkout":
            print(describe(case)["text"])
            print()


if __name__ == "__main__":
    main()
