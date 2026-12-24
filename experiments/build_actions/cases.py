"""Forty independent build runs with the same successful visible result.

Each poll lists newly successful job numbers. A leading * marks a desk that
observed commits. Each row fixes the first and saved second archive replies,
the event on reopening, and the expected action before consulting the host.
"""

from ..build_reopen.cases import openings
from ..build_review.cases import capture, desk

FROZEN = "a2435a9a7e15ea675c559fbe7992ced11ab926f2b74f18a52107ac04becdab82"

# Left polls, right polls, first answer, saved answer, event, gold action.
_SCENARIOS = (
    ("3 12", "3 12", "together", "together", "same", "keep"),
    ("1 23", "123", "before", "after", "reapproved", "keep"),
    ("2 13", "2 13", "after", "together", "publish-after", "replace"),
    ("13 2", "1 23", "before", "after", "publish-gap", "replace"),
    ("123", "1 3 2", "before", "after", "first-correction", "first"),
    ("*123", "123", "together", "gap", "first-correction", "first"),
    ("12 3", "12 3", "after", "before", "first-correction", "plan"),
    ("123", "3 2 1", "before", "after", "publish-gap", "plan"),
    ("23 1", "2 13", "before", "gap", "first-gap", "hold"),
    ("3 12", "13 2", "before", "before", "withdraw-second", "hold"),
    ("12 34", "12 34", "after", "gap", "reapproved", "keep"),
    ("*1 234", "1 234", "together", "before", "same", "keep"),
    ("2 134", "2 134", "before", "gap", "publish-before", "replace"),
    ("13 24", "134 2", "before", "after", "publish-together", "replace"),
    ("14 23", "1 4 2 3", "before", "together", "first-correction", "first"),
    ("*12 34", "12 34", "together", "together", "first-correction", "first"),
    ("4 12 3", "4 12 3", "before", "before", "first-correction", "plan"),
    ("123 4", "1 23 4", "before", "gap", "publish-after", "plan"),
    ("24 13", "2 14 3", "before", "before", "generation", "hold"),
    ("13 2 4", "13 24", "before", "after", "offline-2", "hold"),
    ("45 13 2", "4 5 13 2", "before", "before", "same", "keep"),
    ("3 245 1", "*3 245 1", "together", "together", "reapproved", "keep"),
    ("13 25 4", "13 25 4", "together", "before", "publish-together", "replace"),
    ("5 24 1 3", "5 2 14 3", "before", "gap", "publish-after", "replace"),
    ("124 35", "1 2 4 3 5", "before", "before", "first-correction", "first"),
    ("5 13 24", "5 3 1 4 2", "before", "after", "first-correction", "first"),
    ("14 23 5", "1 4 2 3 5", "before", "before", "publish-together", "plan"),
    ("24 1 35", "24 1 35", "together", "after", "first-correction", "plan"),
    ("1 25 34", "1 245 3", "before", "before", "new-poll", "hold"),
    ("4 5 13 2", "4 5 13 2", "after", "after", "revision-3", "hold"),
    ("16 3 245", "16 3 245", "after", "after", "reapproved", "keep"),
    ("246 135", "*246 135", "together", "gap", "same", "keep"),
    ("24 16 35", "2 14 6 35", "before", "after", "publish-gap", "replace"),
    ("4 1 23 5 6", "4 1 23 5 6", "after", "after", "publish-before", "replace"),
    ("25 16 34", "2 5 1 6 3 4", "before", "together", "first-correction", "first"),
    ("1 35 24 6", "*1 35 24 6", "together", "together", "first-correction", "first"),
    ("5 13 24 6", "5 1 3 4 2 6", "before", "after", "publish-before", "plan"),
    ("4 15 23 6", "4 15 23 6", "before", "gap", "first-correction", "plan"),
    ("16 2 34 5", "16 2 3 4 5", "before", "gap", "target-3", "hold"),
    ("14 36 25", "1 34 6 25", "before", "together", "withdraw-first", "hold"),
)


def _desk(polls, run):
    batches = polls.removeprefix("*").split()
    states = ["Q"] * sum(map(len, batches))
    records = [capture("".join(states), run=run)]
    for batch in batches:
        for job in batch:
            states[int(job) - 1] = "S"
        records.append(capture("".join(states), run=run))
    return desk(records, polls.startswith("*"))


def cases():
    for run, (left, right, first, saved, event, gold) in enumerate(_SCENARIOS, 7201):
        name = f"run-{run}"
        desks = [_desk(left, run), _desk(right, run)]
        case = next(
            c
            for c in openings(name, desks, first)
            if (c["old"]["answer"]["answer"] or "gap") == saved
        )
        trial = next(t for t in case["trials"] if t["name"] == event)
        yield dict(name=name, case=case, trial=trial, gold=gold)
