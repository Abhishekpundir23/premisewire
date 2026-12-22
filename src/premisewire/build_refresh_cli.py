"""Read an active host decision twice and display only what survived the check."""

import sqlite3
import sys
from contextlib import ExitStack, closing
from pathlib import Path

from .build_answer import MAX_BUILD_ANSWER
from .build_archive import read_build_publications
from .build_explanation import MAX_BUILD_EXPLANATION
from .build_refresh import MAX_BUILD_REFRESH, _text, refresh_build_answer, verify_build_refresh
from .build_review_cli import _input, _json
from .model import WireError
from .protocol import canonical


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


def refresh(args, read, left, right, expected):
    with ExitStack() as files:
        return _refresh(args, read, left, right, expected, files)


def _refresh(args, read, left, right, expected, files):
    previous = _input(read, args.previous, MAX_BUILD_ANSWER, "previous answer")
    explanation = _input(read, args.explanation, MAX_BUILD_EXPLANATION, "explanation packet")
    bookmark = _json(_input(read, args.bookmark, MAX_BUILD_REFRESH, "bookmark"), "bookmark")
    journal = Path(args.journal)
    identity = monitor = version = None

    def authority():
        return _json(_input(read, args.authority, MAX_BUILD_REFRESH, "authority"), "authority")

    def lookup(permission):
        nonlocal identity, monitor, version
        identity = _identity(journal)
        uri = journal.resolve().as_uri() + "?mode=ro"
        monitor = files.enter_context(closing(sqlite3.connect(uri, uri=True)))
        version = _version(monitor)
        return read_build_publications(
            journal, explanation, left, right, expected=expected, permission=permission
        )

    inputs = (previous, explanation, left, right)
    options = dict(expected=expected, bookmark=bookmark, authority=authority, lookup=lookup)
    if args.verify is None:
        result = refresh_build_answer(*inputs, **options)
    else:
        packet = _input(read, args.verify, MAX_BUILD_REFRESH, "refresh packet")
        result = verify_build_refresh(packet, *inputs, **options)
    if result["current"] is not None:
        # Also catch an ordinary rename or edit while the CLI held the prior
        # file open. A file identity check cannot replace the host generation.
        try:
            if version != _version(monitor) or identity != _identity(journal):
                raise WireError("journal changed during the check")
        except (OSError, sqlite3.Error):
            raise WireError("journal no longer available after the check") from None
    if args.html is not None:
        from .build_refresh_view import _page

        output = _page(result)
    elif args.text is not None:
        output = _text(result) + "\n"
    else:
        output = canonical(result)
    sys.stdout.buffer.write(output.encode())
    return 0
