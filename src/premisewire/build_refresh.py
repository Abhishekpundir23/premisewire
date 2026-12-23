"""Recheck an accepted build answer without reopening a retired archive."""

import re
from collections.abc import Callable
from hashlib import sha256

from .build_answer import MAX_BUILD_ANSWER, _grant, _relation, _sequence, verify_build_answer
from .build_explanation import verify_build_explanation
from .build_review import _copy
from .model import WireError
from .protocol import NAME, _hash, canonical

MAX_BUILD_REFRESH = 4096


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)


def bookmark_build_answer(
    previous: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    grant: dict,
    lookup: Callable[[], dict],
) -> dict:
    """Check the original answer on acceptance. The host must protect this bookmark."""
    checked = verify_build_answer(
        previous, explanation, left, right, expected=expected, grant=grant, lookup=lookup
    )
    return dict(
        format="premisewire/build-bookmark/1",
        answer=_hash(checked),
        grant=checked["grant"],
        archive=grant["archive"],
        revision=grant["revision"],
    )


def _answer(report, grant_digest, answer):
    updated = report["exact"].copy()
    if answer is not None:
        updated.update(report["outcomes"][answer])
    return dict(
        format="premisewire/build-answer/1",
        explanation=_hash(report),
        grant=grant_digest,
        question=report["question"],
        answer=answer,
        original=report["exact"],
        updated=updated,
    )


def _historical(previous, report, bookmark):
    saved = _copy(bookmark, MAX_BUILD_REFRESH, "answer bookmark")
    if (
        type(previous) is not bytes
        or not 0 < len(previous) <= MAX_BUILD_ANSWER
        or not report["question"]
        or type(saved) is not dict
        or saved.keys() != {"format", "answer", "grant", "archive", "revision"}
        or saved["format"] != "premisewire/build-bookmark/1"
        or saved["answer"] != sha256(previous).hexdigest()
        or not _digest(saved["grant"])
        or type(saved["archive"]) is not str
        or not NAME.fullmatch(saved["archive"])
        or not _sequence(saved["revision"])
    ):
        raise WireError("expected an independently saved bookmark for this answer")
    # Reconstruct the four possible exact messages. No read under a prior
    # permission is needed, even if that permission has since been withdrawn.
    if not any(
        canonical(_answer(report, saved["grant"], key)).encode() == previous
        for key in (None, *report["outcomes"])
    ):
        raise WireError("saved answer does not belong to this explanation")
    return saved


def _authority(authority):
    try:
        state = authority()
    except Exception:
        raise WireError("could not establish current build authority") from None
    return _validate_authority(state)


def _validate_authority(state):
    state = _copy(state, MAX_BUILD_REFRESH, "build authority")
    if (
        type(state) is not dict
        or state.keys() != {"format", "generation", "context", "permission", "grant"}
        or state["format"] != "premisewire/build-authority/1"
        or not _sequence(state["generation"])
        or not _digest(state["context"])
    ):
        raise WireError("expected a current build authority")
    if state["grant"] is None and state["permission"] is None:
        return state
    grant = state["grant"]
    if type(grant) is not dict or not _digest(grant.get("explanation")):
        raise WireError("expected a matching archive permission and lookup grant")
    key = grant["explanation"]
    _grant(grant, key)
    access = _grant(state["permission"], key, journal=True)
    if any(access[k] != grant[k] for k in ("archive", "revision")):
        raise WireError("archive permission and grant belong to different revisions")
    return state


def _active(authority, report, saved):
    state = _authority(authority)
    grant = state["grant"]
    if grant is None:
        return state
    key = grant["explanation"]
    if state["context"] == report["context"] and (
        key != _hash(report)
        or grant["archive"] != saved["archive"]
        or grant["revision"] < saved["revision"]
        or (grant["revision"] == saved["revision"] and _hash(grant) != saved["grant"])
    ):
        raise WireError("authority cannot replace this answer under the selected revision")
    return state


def _read(state, report, saved, lookup):
    if state["context"] != report["context"]:
        return "recaptured", None
    if state["grant"] is None:
        return "withdrawn", None
    access = state["permission"].copy()
    try:
        relation = _relation(lambda: lookup(access), state["grant"], report["question"])
    except WireError:
        # An inaccessible or substituted journal must not revive the saved finding.
        return "unavailable", None
    fresh = _answer(report, _hash(state["grant"]), relation)
    return ("current" if _hash(fresh) == saved["answer"] else "replaced"), fresh


def refresh_build_answer(
    previous: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
) -> dict:
    """Sample current authority around, at most, one live journal lookup."""
    report = verify_build_explanation(explanation, left, right, expected=expected)
    saved = _historical(previous, report, bookmark)

    def unchanged():
        verify_build_explanation(explanation, left, right, expected=expected)
        if canonical(_copy(bookmark, MAX_BUILD_REFRESH, "answer bookmark")) != canonical(saved):
            raise WireError("answer bookmark changed during refresh")

    opening = _active(authority, report, saved)
    unchanged()
    status, current = _read(opening, report, saved, lookup)
    if status not in ("withdrawn", "recaptured"):
        unchanged()
    closing = _active(authority, report, saved)
    unchanged()
    if opening != closing:
        status, current = "changed", None
    return dict(
        format="premisewire/build-refresh/1",
        bookmark=_hash(saved),
        opening=_hash(opening),
        closing=_hash(closing),
        status=status,
        current=current,
    )


def verify_build_refresh(
    data: bytes,
    previous: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
) -> dict:
    """Compare the received bytes to a new local refresh, including both authority samples."""
    if type(data) is not bytes or not 0 < len(data) <= MAX_BUILD_REFRESH:
        raise WireError("expected a build refresh packet of at most 4096 bytes")
    result = refresh_build_answer(
        previous,
        explanation,
        left,
        right,
        expected=expected,
        bookmark=bookmark,
        authority=authority,
        lookup=lookup,
    )
    if canonical(result).encode() != data:
        raise WireError("build refresh differs from current local checks")
    return result


_LABELS = {
    "current": "The saved answer still matches the active journal.",
    "replaced": "A newer archive revision replaces the saved answer.",
    "recaptured": "The capture history changed. Start a new comparison.",
    "withdrawn": "The host has withdrawn permission to read this record.",
    "unavailable": "The active journal or its record could not be verified.",
    "changed": "Authority changed during the check. Refresh again.",
}


def _text(result):
    lines = ["The earlier answer remains on file.", _LABELS[result["status"]]]
    if result["current"] is None:
        lines.append("No current answer is available.")
    else:
        answer = result["current"]
        if answer["answer"] is None:
            lines.append("The journal lacks a reliable first save for one or both jobs.")
        evidence = answer["updated"]["evidence"]
        label = "the same" if evidence == "same" else evidence
        lines.append(f"At this check, the evidence histories are {label}.")
    lines.append("This check does not authorize a release.")
    return "\n".join(lines)


def render_build_refresh(
    data: bytes,
    previous: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    lookup: Callable[[dict], dict],
) -> str:
    """Recheck before display. Never fall back to the previous decision."""
    return _text(
        verify_build_refresh(
            data,
            previous,
            explanation,
            left,
            right,
            expected=expected,
            bookmark=bookmark,
            authority=authority,
            lookup=lookup,
        )
    )
