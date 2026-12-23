"""Serve only the two approved publication positions for an independently pinned question."""

import sqlite3
from collections.abc import Callable
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from .build_answer import _relation
from .build_archive import _monitor, read_build_publications
from .build_explanation import verify_build_explanation
from .build_refresh import _authority, _digest
from .model import WireError
from .protocol import _hash, canonical, decode

MAX_BUILD_READ = 512


def _request(data):
    if type(data) is not bytes or not 0 < len(data) <= MAX_BUILD_READ:
        raise WireError("expected a short archive read request")
    doc = decode(data)
    if (
        type(doc) is not dict
        or doc.keys() != {"format", "authority", "nonce"}
        or doc["format"] != "premisewire/build-read/1"
        or not _digest(doc["authority"])
        or not _digest(doc["nonce"])
        or canonical(doc).encode() != data
    ):
        raise WireError("invalid archive read request")
    return doc


def answer_build_read(
    request: bytes,
    journal: str | Path,
    explanation: bytes,
    left: list[dict],
    right: list[dict],
    *,
    expected: dict,
    authority: Callable[[], dict],
) -> bytes:
    """Read one local record for a trusted channel. Never accept a path or grant from a peer.

    The request digest binds a reply to one reader challenge. It does not authenticate
    a reader or confer permission. The host protects the channel and selects every input.
    """
    query = _request(request)
    inputs = explanation, left, right
    report = verify_build_explanation(*inputs, expected=expected)
    state = _authority(authority)
    grant = state["grant"]
    if (
        grant is None
        or report["question"] is None
        or state["context"] != report["context"]
        or grant["explanation"] != _hash(report)
        or query["authority"] != _hash(state)
    ):
        raise WireError("archive read is not authorized")
    verify_build_explanation(*inputs, expected=expected)
    # Keep the SQLite version monitor open across BOTH the read and the final
    # authority callback. A failed lookup still gets a closing permission check.
    path = Path(journal)
    try:
        with ExitStack() as resources:
            try:
                confirm = resources.enter_context(_monitor(path))
                row = read_build_publications(
                    path, *inputs, expected=expected, permission=state["permission"]
                )
                _relation(lambda: row, grant, report["question"])
            finally:
                closing = _authority(authority)
            if closing != state:
                raise WireError("archive permission changed")
            verify_build_explanation(*inputs, expected=expected)
            confirm()
    except (OSError, sqlite3.Error, ValueError):
        raise WireError("could not confirm the authorized publication record") from None
    return canonical(
        dict(
            format="premisewire/build-read-result/1",
            request=sha256(request).hexdigest(),
            first=row["first"],
        )
    ).encode()
