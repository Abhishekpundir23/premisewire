"""Derive candidate questions, outcomes and archive rows from possible full histories."""

import json
from dataclasses import dataclass
from itertools import combinations

from premisewire import canonical

from ..build_answer.records import read_local
from ..build_explanation.cases import stamp
from ..build_explanation.reference import (
    ANSWERS,
    SIDES,
    allowed,
    first_batch,
    first_seen,
    relation,
)
from ..journal.schedules import require


def pairs_in(branch):
    return branch["left"] * branch["right"]


@dataclass
class Choice:
    question: dict
    additional: int
    outcomes: dict
    witnesses: dict

    def rank(self):
        decided = [v for v in self.outcomes.values() if v["evidence"] != "uncertain"]
        # min() preserves the first candidate on ties.
        return -len(decided), -sum(map(pairs_in, decided)), self.additional


def _counts(left, right, shared):
    result = "different" if shared == 0 else "same" if left == right == 1 else "uncertain"
    return dict(left=left, right=right, shared=shared, evidence=result)


def _saves(order):
    return {j: k for k, batch in enumerate(order, 1) for j in batch}


def _full_read(options, first):
    """Compare the complete vectors of local save ranks in job order."""
    left, right = ({tuple(sorted(_saves(order).items())) for order in desk} for desk in options)
    require(len(left) == len(options[0]) and len(right) == len(options[1]), "lost complete order")
    result = _counts(len(left), len(right), len(left & right))
    require(all(first["updated"][k] == v for k, v in result.items()), "full history counts")


def _enumerate(desks, at, first):
    options = [allowed(x, d["mode"]) for x, d in zip(at, desks, strict=True)]
    q = first["question"]
    side = SIDES.index(q["side"])
    options[side] = {
        order for order in options[side] if relation(order, *q["jobs"]) == first["answer"]
    }
    _full_read(options, first)
    for jobs in combinations(sorted(at[0]), 2):
        for index, orders in enumerate(options):
            groups = {key: set() for key in ANSWERS}
            for order in orders:
                groups[relation(order, *jobs)].add(order)
            if sum(bool(group) for group in groups.values()) == 1:
                continue
            outcomes, witnesses = {}, {}
            for key, group in groups.items():
                require(group, "a partially constrained relation")
                remaining = options.copy()
                remaining[index] = group
                left, right = remaining
                outcomes[key] = _counts(len(left), len(right), len(left & right))
                witnesses[key] = (min(left), min(right))
            yield index, jobs, outcomes, witnesses


def _wide(desks, at, first):
    jobs = tuple(range(1, 17))
    require(
        [d["mode"] for d in desks] == ["commits", "snapshots"]
        and at[0] == at[1] == dict.fromkeys(jobs, 2)
        and first["question"] == dict(side="right", jobs=[1, 2], interval=[1, 2])
        and first["answer"] == "together",
        "unexpected wide control",
    )
    # Fuse tied 1 and 2. Each other pair now compares two of 15 items.
    outcomes = {k: _counts(1, n, int(k == "together")) for k, n in first_batch(15).items()}

    def split(job):
        batch = (1, 2) if job <= 2 else (job,)
        return batch, tuple(j for j in jobs if j not in batch)

    for i, j in combinations(jobs, 2):
        if (i, j) != (1, 2):
            witnesses = {
                "before": ((jobs,), split(i)),
                "together": ((jobs,), (jobs,)),
                "after": ((jobs,), split(j)),
            }
            yield 1, (i, j), outcomes, witnesses


def _positions(question):
    return {(question["side"], job) for job in question["jobs"]}


def choices(desks, first):
    """Visit by ascending job pair then left desk before right desk."""
    at = [first_seen(d["captures"]) for d in desks]
    require(at[0].keys() == at[1].keys(), "incompatible decisive jobs")
    original = first["updated"]
    require(original["evidence"] == "uncertain" and first["answer"] in ANSWERS, "first answer")
    candidates = _wide if len(at[0]) == 16 else _enumerate
    result = []
    for side, jobs, branches, witnesses in candidates(desks, at, first):
        end = at[side][jobs[0]]
        require(end == at[side][jobs[1]], "known order")
        question = dict(side=SIDES[side], jobs=list(jobs), interval=[end - 1, end])
        extra = len(_positions(question) - _positions(first["question"]))
        require(extra > 0, "duplicate question")
        for field in ("left", "right", "shared"):
            expected = original[field] * (1 if field in ("shared", SIDES[side]) else 3)
            require(sum(b[field] for b in branches.values()) == expected, "lost schedules")
        require(sum(map(pairs_in, branches.values())) == pairs_in(original), "lost pairs")
        result.append(Choice(question, extra, branches, witnesses))
    require(result, "no second question")
    return result


def _record(target, q, revision, orders, omit=None):
    side = q["side"]
    order = orders[SIDES.index(side)]
    positions = _saves(order)
    first = [None if j == omit else positions[j] for j in q["jobs"]]
    scope = dict(explanation=target, archive=side + "-log", revision=revision)
    row = dict(format="premisewire/build-publications/1", **scope, question=q, first=first)
    grant = dict(format="premisewire/build-lookup/1", **scope, record=stamp(row))
    return row, grant


def realizations(trial, selected, count):
    """A fresh archive per counterfactual, with consistent positions on repeated jobs."""
    first = json.loads(trial["packet"])
    original = first["updated"]
    q = selected.question
    for index, answer in enumerate((*ANSWERS, None), 1):
        orders = selected.witnesses[answer or "before"]
        revision = 4 * (trial["row"]["revision"] - 1) + index
        row, grant = _record(first["explanation"], first["question"], revision, orders)
        require(read_local(row["first"]) == first["answer"], "incorrect first witness")
        packet = dict(first, grant=stamp(grant))
        plan = dict(
            format="premisewire/build-followup/1",
            first=stamp(packet),
            original=original,
            candidates=count,
            additional=selected.additional,
            question=q,
            outcomes=selected.outcomes,
        )
        omit = None
        if answer is None:
            extra = _positions(q) - _positions(first["question"])
            omit = min(j for _, j in extra)
        next_row, next_grant = _record(stamp(plan), q, revision, orders, omit)
        require(read_local(next_row["first"]) == answer, "incorrect second witness")
        updated = original
        if answer is not None:
            updated = dict(selected.outcomes[answer], verdict=original["verdict"])
        result = dict(
            format="premisewire/build-followup-answer/1",
            plan=stamp(plan),
            grant=stamp(next_grant),
            answer=answer,
            updated=updated,
        )
        yield dict(
            first=canonical(packet),
            row=row,
            grant=grant,
            plan=canonical(plan),
            next_row=next_row,
            next_grant=next_grant,
            result=canonical(result),
        )
