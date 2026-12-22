"""Build a trusted test archive from compatible local saves and read it directly."""

from premisewire import canonical

from ..build_explanation.cases import stamp
from ..build_explanation.reference import ANSWERS, allowed, check, first_seen, relation
from ..journal.schedules import require


def witnesses(desk, jobs):
    """Pick one concrete order for each relation without using the product examples."""
    first = first_seen(desk["captures"])
    if len(first) == 16:
        # check() separately validates the shape of this one wide control.
        require(jobs == [1, 2], "unexpected wide jobs")
        rest = tuple(range(3, 17))
        return [((1,), (2, *rest)), ((1, 2, *rest),), ((2,), (1, *rest))]
    orders = sorted(allowed(first, desk["mode"]))
    return [
        next(order for order in orders if relation(order, *jobs) == answer) for answer in ANSWERS
    ]


def read_local(first):
    """A direct script can read the same trusted pair without a handoff."""
    i, j = first
    if i is None or j is None:
        return None
    if i == j:
        return "together"
    return "before" if i < j else "after"


def archive_rows(report, left, right):
    """Return the record, independent host permission and expected answer per case."""
    checked = check(report, left, right)
    if not checked:
        return []
    # The reference derived each branch by filtering actual orders, or by
    # counting first batches in the one 16-job case.
    branches = checked[0]
    question = report["question"]
    side, jobs = question["side"], question["jobs"]
    desk = left if side == "left" else right
    rows = []
    for order, answer in zip(witnesses(desk, jobs), ANSWERS, strict=True):
        saves = {job: n for n, group in enumerate(order, 1) for job in group}
        first = [saves[job] for job in jobs]
        require(read_local(first) == answer, "inconsistent publication numbers")
        rows.append(first)
    rows += [[None, rows[0][1]], [rows[1][0], None], [None, None]]

    original = report["exact"]
    trials = []
    for revision, first in enumerate(rows, 1):
        scope = dict(explanation=stamp(report), archive=side + "-log", revision=revision)
        row = dict(
            format="premisewire/build-publications/1", **scope, question=question, first=first
        )
        grant = dict(format="premisewire/build-lookup/1", **scope, record=stamp(row))
        answer = read_local(first)
        updated = (
            original if answer is None else dict(branches[answer], verdict=original["verdict"])
        )
        expected = dict(
            format="premisewire/build-answer/1",
            explanation=scope["explanation"],
            grant=stamp(grant),
            question=question,
            answer=answer,
            original=original,
            updated=updated,
        )
        trials.append(dict(row=row, grant=grant, packet=canonical(expected)))
    return trials
