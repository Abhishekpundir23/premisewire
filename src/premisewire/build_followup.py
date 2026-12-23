"""Ask one more independently permitted question about two build histories."""

import sqlite3
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from ._build_conditions import _choose, _order
from .build_answer import MAX_BUILD_ANSWER, _grant, _relation, verify_build_answer
from .build_archive import _monitor, _project
from .build_review import _authorized, _copy
from .model import WireError
from .protocol import _hash, canonical

MAX_BUILD_FOLLOWUP = 4096


def _packet(data):
    if type(data) is not bytes or not 0 < len(data) <= MAX_BUILD_FOLLOWUP:
        raise WireError("expected a follow-up packet of at most 4096 bytes")


def _match(data, value):
    if data != canonical(value).encode():
        raise WireError("build follow-up differs from the checked inputs")
    return value


def _capture(lookup, rows):
    def read():
        row = _copy(lookup(), MAX_BUILD_ANSWER, "publication record")
        rows.append(row)
        return row

    return read


def _plan(first, explanation, left, right, expected, grant, lookup):
    rows = []
    prior = verify_build_answer(
        first,
        explanation,
        left,
        right,
        expected=expected,
        grant=grant,
        lookup=_capture(lookup, rows),
    )
    if prior["answer"] is None or prior["updated"]["evidence"] != "uncertain":
        raise WireError("expected a complete first answer with uncertain evidence")
    _, a, b = _authorized(left, right, expected)
    plan = _choose(prior, a, b)
    desk = a if plan["question"]["side"] == "left" else b
    return plan, rows[0], desk


def plan_build_followup(
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> dict:
    """Recheck the first answer and rank all remaining questions without asking one."""
    plan, _, _ = _plan(first, explanation, left, right, expected, grant, lookup)
    return plan


def verify_build_followup(
    data: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> dict:
    """Recompute the exact recommendation and all three conditional counts."""
    _packet(data)
    result = plan_build_followup(
        first, explanation, left, right, expected=expected, grant=grant, lookup=lookup
    )
    return _match(data, result)


def _consistent(old, question, positions, desk):
    if old["question"]["side"] != question["side"]:
        return  # The desks have independent clocks.
    for i, x in zip(old["question"]["jobs"], old["first"], strict=True):
        for j, y in zip(question["jobs"], positions, strict=True):
            a, b = desk.first[i], desk.first[j]
            if (i == j and x != y) or (
                a != b and x is not None and y is not None and _order(a, b) != _order(x, y)
            ):
                raise WireError("inconsistent first publications at the same desk")


def _prepare(
    plan, first, explanation, left, right, expected, grant, lookup, permission, *, journal
):
    _packet(plan)
    digest = sha256(plan).hexdigest()
    access = _grant(permission, digest, journal=journal)
    report, row, desk = _plan(first, explanation, left, right, expected, grant, lookup)
    _match(plan, report)
    question = report["question"]
    if question["side"] == row["question"]["side"] and (
        row["archive"] != access["archive"] or row["revision"] != access["revision"]
    ):
        raise WireError("both answers from one desk must use the same archive revision")

    original = _grant(grant, row["explanation"])

    def unchanged():
        if (
            _grant(permission, digest, journal=journal) != access
            or _grant(grant, row["explanation"]) != original
        ):
            raise WireError("permission changed during follow-up")

    unchanged()

    def confirm(positions):
        # Do not invoke the old reader under a replacement permission. The
        # first answer also binds its original explanation, grant and row.
        unchanged()
        verify_build_answer(
            first, explanation, left, right, expected=expected, grant=grant, lookup=lookup
        )
        unchanged()
        _consistent(row, question, positions, desk)

    return report, desk, access, confirm


def answer_build_followup(
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
    next_grant: dict,
    next_lookup: Callable[[], dict],
) -> dict:
    """Check the first record on both sides of a separately authorized second lookup."""
    report, _, access, confirm = _prepare(
        plan, first, explanation, left, right, expected, grant, lookup, next_grant, journal=False
    )
    rows = []
    answer = _relation(_capture(next_lookup, rows), access, report["question"])
    confirm(rows[0]["first"])
    return _reply(report, _hash(access), answer)


def _reply(report, grant_digest, answer):
    updated = report["original"].copy()
    if answer is not None:
        updated.update(report["outcomes"][answer])
    return dict(
        format="premisewire/build-followup-answer/1",
        plan=_hash(report),
        grant=grant_digest,
        answer=answer,
        updated=updated,
    )


def verify_build_followup_answer(
    data: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
    next_grant: dict,
    next_lookup: Callable[[], dict],
) -> dict:
    """Verify a second answer from both local records. Never trust peer counts."""
    _packet(data)
    result = answer_build_followup(
        plan,
        first,
        explanation,
        left,
        right,
        expected=expected,
        grant=grant,
        lookup=lookup,
        next_grant=next_grant,
        next_lookup=next_lookup,
    )
    return _match(data, result)


def read_build_followup_publications(
    path: str | Path,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
    permission: dict,
) -> dict:
    """Project the planned pair inside the trusted host using a separate journal pin."""
    report, desk, access, confirm = _prepare(
        plan, first, explanation, left, right, expected, grant, lookup, permission, journal=True
    )
    try:
        with _monitor(Path(path)) as check:
            row = _project(path, desk, report["question"], access)
            confirm(row["first"])
            check()
            return row
    except WireError:
        raise
    except (OSError, TypeError, ValueError, sqlite3.Error):
        raise WireError("could not read the selected worker journal") from None
