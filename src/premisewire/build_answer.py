"""Check one independently authorized archive reply without changing the original review."""

from collections.abc import Callable

from .build_explanation import verify_build_explanation
from .build_review import _copy
from .model import WireError
from .protocol import NAME, _hash, canonical

MAX_BUILD_ANSWER = 4096


def _sequence(n):
    return type(n) is int and 1 <= n <= 2**53 - 1


def _grant(grant, digest, *, journal=False):
    field = "target" if journal else "record"
    kind = "build-archive" if journal else "build-lookup"
    doc = _copy(grant, MAX_BUILD_ANSWER, "build lookup grant")
    if (
        type(doc) is not dict
        or doc.keys() != {"format", "explanation", "archive", "revision", field}
        or doc["format"] != f"premisewire/{kind}/1"
        or doc["explanation"] != digest
        or type(doc["archive"]) is not str
        or not NAME.fullmatch(doc["archive"])
        or not _sequence(doc["revision"])
        or type(doc[field]) is not str
        or len(doc[field]) != 64
        or any(c not in "0123456789abcdef" for c in doc[field])
    ):
        raise WireError("expected current archive permission for this explanation")
    return doc


def _relation(lookup, permission, question):
    try:
        row = lookup()
    except Exception:
        # Never forward account names, database errors or private paths.
        raise WireError("could not read the authorized publication record") from None
    row = _copy(row, MAX_BUILD_ANSWER, "build publication record")
    positions = row.get("first") if type(row) is dict else None
    if (
        type(positions) is not list
        or len(positions) != 2
        or any(x is not None and not _sequence(x) for x in positions)
    ):
        raise WireError("expected two local publication numbers or nulls")
    expected = dict(
        format="premisewire/build-publications/1",
        explanation=permission["explanation"],
        archive=permission["archive"],
        revision=permission["revision"],
        question=question,
        first=positions,
    )
    if canonical(row) != canonical(expected) or _hash(row) != permission["record"]:
        raise WireError("publication record differs from the authorized lookup")
    a, b = positions
    if a is None or b is None:
        return None
    return "before" if a < b else "after" if a > b else "together"


def answer_build(
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> dict:
    """Read exactly one permitted record. Only the relative order narrows the counts."""
    report = verify_build_explanation(explanation, left, right, expected=expected)
    question = report["question"]
    if question is None:
        raise WireError("this explanation has no open archive question")
    digest = _hash(report)
    permission = _grant(grant, digest)
    relation = _relation(lookup, permission, question)
    # The host may have changed its in-memory evidence during I/O. The
    # immutable explanation binds the order of every poll, even duplicates.
    verify_build_explanation(explanation, left, right, expected=expected)
    if _grant(grant, digest) != permission:
        raise WireError("archive permission changed during lookup")
    original = report["exact"]
    updated = original.copy()
    if relation is not None:
        updated.update(report["outcomes"][relation])
    return dict(
        format="premisewire/build-answer/1",
        explanation=digest,
        grant=_hash(permission),
        question=question,
        answer=relation,
        original=original,
        updated=updated,
    )


def verify_build_answer(
    data: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> dict:
    """Compare a received answer against a fresh, independent local lookup."""
    if type(data) is not bytes or not 0 < len(data) <= MAX_BUILD_ANSWER:
        raise WireError("expected a build answer packet of at most 4096 bytes")
    result = answer_build(explanation, left, right, expected=expected, grant=grant, lookup=lookup)
    if canonical(result).encode() != data:
        raise WireError("build answer differs from the verified archive lookup")
    return result


def _text(result):
    q = result["question"]
    i, j = q["jobs"]
    start, end = q["interval"]
    lines = [
        "Original evidence history is uncertain.",
        f"Checked the {q['side']} desk after capture {start} through capture {end}.",
    ]
    what = result["answer"]
    if what is None:
        lines.append(f"The archive lacks a first save for one or both jobs ({i} and {j}).")
    elif what == "together":
        lines.append(f"The desk saved jobs {i} and {j} together.")
    else:
        lines.append(f"The desk saved job {i} {what} job {j}.")
    updated = result["updated"]
    label = "the same" if updated["evidence"] == "same" else updated["evidence"]
    lines.append(f"With this record, evidence history is {label}.")
    if what is not None and label == "uncertain":
        lines.append("Other orders are still possible.")
    lines.append("The original report is unchanged. This comparison does not authorize a release.")
    return "\n".join(lines)


def render_build_answer(
    data: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> str:
    """Render only a locally checked answer, without archive identifiers or save numbers."""
    return _text(
        verify_build_answer(
            data, explanation, left, right, expected=expected, grant=grant, lookup=lookup
        )
    )
