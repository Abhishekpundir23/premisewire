"""Read only the authorized projections while monitoring both SQLite journals."""

from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from .build_archive import _monitor, _project
from .build_followup import _match, _packet
from .build_reopen import _ACCEPT, _run


def _journals(journal, next_journal, inputs, expected, authority, bookmark):
    paths = {"first": journal, "second": next_journal}
    with ExitStack() as stack:
        monitors = {}

        def sample():
            state = authority()
            # Notice a writer during the host decision, including before
            # opening a second journal or returning a final finding.
            for confirm in monitors.values():
                confirm()
            return state

        def read(key, permission, question, desk):
            # Do not stat, resolve or open the second path until the first
            # answer and both current permissions have survived a new sample.
            path = Path(paths[key])
            if path not in monitors:
                monitors[path] = stack.enter_context(_monitor(path))
            return _project(path, desk, question, permission)

        return _run(*inputs, expected=expected, authority=sample, bookmark=bookmark, read=read)


def bookmark_build_followup_journals(
    journal: str | Path,
    next_journal: str | Path,
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    authority: Callable[[], dict],
) -> dict:
    """Verify both live journals before saving a protected follow-up bookmark."""
    inputs = answer, plan, first, explanation, left, right
    return _journals(journal, next_journal, inputs, expected, authority, _ACCEPT)


def refresh_build_followup_journals(
    journal: str | Path,
    next_journal: str | Path,
    answer: bytes,
    plan: bytes,
    first: bytes,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    bookmark: dict,
    authority: Callable[[], dict],
    verify: bytes | None = None,
) -> dict:
    """Reopen the approved journals and optionally verify a received refresh."""
    if verify is not None:
        _packet(verify)
    inputs = answer, plan, first, explanation, left, right
    result = _journals(journal, next_journal, inputs, expected, authority, bookmark)
    return _match(verify, result) if verify is not None else result
