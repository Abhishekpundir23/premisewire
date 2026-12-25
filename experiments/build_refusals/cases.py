"""Fresh two-desk reviews, with expected decisions declared before checking.

Each space starts a new poll. Digits are job numbers completing in that poll.
A leading * means a record of actual saves. On stale trials the original menu
was shown before the scheduled change. On fresh trials it was shown after it.
The gold action names the live decision, even if the old menu must be retired.
"""

from ..build_reopen.cases import openings
from ..build_review.cases import capture, desk

FROZEN = "5c645470c6f0d2bf76591fe8fff44cfa7a239a14071c1a56fe244bce3b12f5aa"

# Left polls, right polls, first and saved second replies, event, gold, stale.
_SCENARIOS = (
    # 4 jobs
    ("12 4 3", "12 4 3", "together", "gap", "same", "keep", False),
    ("2 134", "*2 134", "together", "before", "reapproved", "keep", False),
    ("2 4 13", "24 13", "before", "after", "reapproved", "keep", True),
    ("23 14", "1234", "before", "together", "reapproved", "keep", True),
    ("24 13", "24 13", "after", "gap", "publish-before", "replace", False),
    ("3 12 4", "3 12 4", "before", "before", "publish-gap", "replace", False),
    ("23 1 4", "23 1 4", "after", "together", "publish-after", "replace", True),
    ("4 2 13", "24 13", "before", "gap", "publish-together", "replace", True),
    ("23 14", "2 13 4", "before", "gap", "first-correction", "first", False),
    ("*234 1", "234 1", "together", "before", "first-correction", "first", False),
    ("1234", "23 14", "before", "after", "first-correction", "first", True),
    ("2 14 3", "24 13", "before", "together", "first-correction", "first", True),
    ("23 14", "23 14", "together", "gap", "first-correction", "plan", False),
    ("234 1", "3 4 2 1", "before", "before", "publish-gap", "plan", False),
    ("124 3", "124 3", "after", "after", "first-correction", "plan", True),
    ("4 12 3", "1234", "before", "together", "publish-before", "plan", True),
    ("4 23 1", "4 123", "before", "gap", "first-gap", "hold", False),
    ("4 123", "4 123", "after", "before", "new-poll", "hold", False),
    ("1234", "*1234", "together", "after", "withdraw-first", "hold", True),
    ("13 24", "13 24", "before", "together", "withdraw-second", "hold", True),
    # 5 jobs
    ("12 5 4 3", "12 5 4 3", "together", "before", "same", "keep", False),
    ("5 3 124", "*5 3 124", "together", "after", "same", "keep", False),
    ("4 2 15 3", "24 15 3", "before", "together", "reapproved", "keep", True),
    ("5 13 24", "5 1234", "before", "gap", "reapproved", "keep", True),
    ("45 23 1", "45 23 1", "after", "before", "publish-gap", "replace", False),
    ("1 5 24 3", "1 5 24 3", "before", "after", "publish-together", "replace", False),
    ("23 1 5 4", "23 1 5 4", "after", "together", "publish-before", "replace", True),
    ("4 1 2 35", "4 12 35", "before", "gap", "publish-after", "replace", True),
    ("34 25 1", "4 35 2 1", "before", "before", "first-correction", "first", False),
    ("*5 124 3", "5 124 3", "together", "after", "first-correction", "first", False),
    ("1245 3", "24 15 3", "before", "together", "first-correction", "first", True),
    ("5 3 14 2", "5 13 24", "before", "gap", "first-correction", "first", True),
    ("13 24 5", "13 24 5", "together", "before", "first-correction", "plan", False),
    ("2 345 1", "2 3 4 5 1", "before", "together", "publish-after", "plan", False),
    ("345 1 2", "345 1 2", "after", "together", "first-correction", "plan", True),
    ("4 5 12 3", "4 1235", "before", "before", "publish-gap", "plan", True),
    ("5 12 3 4", "5 123 4", "before", "before", "withdraw-first", "hold", False),
    ("4 1 235", "4 1 235", "after", "after", "offline-2", "hold", False),
    ("2345 1", "*2345 1", "together", "together", "withdraw-1", "hold", True),
    ("3 15 24", "3 15 24", "before", "gap", "withdraw-3", "hold", True),
    # 6 jobs
    ("25 4 6 1 3", "25 4 6 1 3", "together", "after", "same", "keep", False),
    ("4 3 125 6", "*4 3 125 6", "together", "together", "reapproved", "keep", False),
    ("1 4 5 2 36", "1 4 25 36", "before", "gap", "reapproved", "keep", True),
    ("24 56 3 1", "2456 3 1", "before", "before", "reapproved", "keep", True),
    ("2 56 34 1", "2 56 34 1", "after", "together", "publish-after", "replace", False),
    ("1 6 5 23 4", "1 6 5 23 4", "before", "together", "publish-before", "replace", False),
    ("13 4 5 6 2", "13 4 5 6 2", "after", "gap", "publish-together", "replace", True),
    ("1 2 3 56 4", "1 23 56 4", "before", "before", "publish-gap", "replace", True),
    ("6 1 45 23", "6 1 5 24 3", "before", "after", "first-correction", "first", False),
    ("*234 5 1 6", "234 5 1 6", "together", "together", "first-correction", "first", False),
    ("1 3456 2", "1 45 36 2", "before", "gap", "first-correction", "first", True),
    ("6 2 4 13 5", "6 2 34 15", "before", "before", "first-correction", "first", True),
    ("15 36 4 2", "15 36 4 2", "together", "after", "first-correction", "plan", False),
    ("5 234 1 6", "5 2 3 4 1 6", "before", "together", "publish-before", "plan", False),
    ("6 1 245 3", "6 1 245 3", "after", "gap", "first-correction", "plan", True),
    ("5 24 1 3 6", "1245 3 6", "before", "before", "publish-together", "plan", True),
    ("2 6 15 3 4", "2 6 135 4", "before", "after", "withdraw-second", "hold", False),
    ("5 3 1 246", "5 3 1 246", "after", "together", "revision-3", "hold", False),
    ("1345 2 6", "*1345 2 6", "together", "gap", "withdraw-2", "hold", True),
    ("6 15 34 2", "6 15 34 2", "before", "before", "withdraw-on-failure", "hold", True),
)


def _desk(polls, run):
    batches = polls.removeprefix("*").split()
    states = ["Q"] * sum(map(len, batches))
    records = [capture("".join(states), run=run)]
    # Rotate the first job's outcome independently of the menu action and age.
    for batch in batches:
        for job in batch:
            states[int(job) - 1] = "SFT"[run % 3] if job == "1" else "S"
        records.append(capture("".join(states), run=run))
    return desk(records, polls.startswith("*"))


def cases():
    for run, (left, right, first, saved, event, gold, stale) in enumerate(_SCENARIOS, 7301):
        name = f"review-{run}"
        desks = [_desk(left, run), _desk(right, run)]
        case = next(
            item
            for item in openings(name, desks, first)
            if (item["old"]["answer"]["answer"] or "gap") == saved
        )
        trials = {t["name"]: t for t in case["trials"]}
        live = trials[event]
        shown = trials["same"] if stale else live
        yield dict(name=name, case=case, shown=shown, live=live, gold=gold, stale=stale)
