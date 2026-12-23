"""Project one job pair from a host-selected SQLite publication journal."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .build_answer import _grant
from .build_explanation import verify_build_explanation
from .build_review import _authorized
from .github import _restore
from .journal_store import JournalStore
from .model import WireError
from .protocol import _hash


def _positions(history, journal, jobs):
    # Polls may cut a gap but cannot split a recorded commit. Checking just
    # the closing snapshot would miss an archive that reverses an earlier poll.
    if journal.snapshot != history.journal.snapshot:
        raise WireError("archive and worker have different evidence")
    saved = set()
    spans = []
    first = {}
    for number, group in enumerate(journal.boundaries, 1):
        prior = frozenset(saved)
        for key in group["events"]:
            first[key] = number if group["kind"] == "commit" else None
            saved.add(key)
        spans.append((prior, frozenset(saved), group["kind"]))
    observed = set()
    for group in history.journal.boundaries:
        observed.update(group["events"])
        if not any(
            observed == end or (kind == "gap" and start < observed < end)
            for start, end, kind in spans
        ):
            raise WireError("archive conflicts with a worker observation")
    # The checked GitHub policy assigns agent jobN to selected job N.
    by_agent = {event.agent: first[event.id] for event in journal.events}
    return [by_agent[f"job{n}"] for n in jobs]


def read_build_publications(
    path: str | Path,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    permission: dict,
) -> dict:
    """Read one projection from an independently pinned worker journal in read-only mode.

    The archive service needs access to the entire journal. Only the two
    positions leave this function. Keep the projection inside the trusted host.
    """
    report = verify_build_explanation(explanation, left, right, expected=expected)
    question = report["question"]
    if question is None:
        raise WireError("this explanation has no open archive question")
    digest = _hash(report)
    access = _grant(permission, digest, journal=True)
    context, a, b = _authorized(left, right, expected)
    if _hash(context) != report["context"]:
        raise WireError("worker history changed before lookup")
    history = a if question["side"] == "left" else b
    result = _project(path, history, question, access)
    verify_build_explanation(explanation, left, right, expected=expected)
    if _grant(permission, digest, journal=True) != access:
        raise WireError("journal permission changed during lookup")
    return result


def _project(path, history, question, access):
    side = question["side"]
    _, (policy, _) = _restore(history.last)
    try:
        journal = JournalStore(path, policy, side, read_only=True).read()
    except (OSError, TypeError, ValueError):
        raise WireError("could not read the selected worker journal") from None
    if journal.pin != access["target"]:
        raise WireError("archive differs from the independently approved journal")
    positions = _positions(history, journal, question["jobs"])
    return dict(
        format="premisewire/build-publications/1",
        archive=access["archive"],
        revision=access["revision"],
        explanation=access["explanation"],
        question=question,
        first=positions,
    )


def _identity(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _version(connection):
    # data_version only compares samples on the same open connection. It
    # also detects commits visible through SQLite's write-ahead log.
    row = connection.execute("PRAGMA main.data_version").fetchone()
    if not row or type(row[0]) is not int:
        raise WireError("could not observe journal version")
    return row[0]


@contextmanager
def _monitor(path):
    """Keep one data-version connection alive through the closing permission check."""
    identity = _identity(path)
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        version = _version(db)

        def confirm():
            try:
                if version != _version(db) or identity != _identity(path):
                    raise WireError("journal changed during the check")
            except (OSError, sqlite3.Error):
                raise WireError("journal no longer available after the check") from None

        yield confirm
