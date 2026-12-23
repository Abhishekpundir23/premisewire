"""Read an active host decision twice and display only what survived the check."""

import sys
from contextlib import ExitStack
from pathlib import Path

from .build_answer import MAX_BUILD_ANSWER
from .build_archive import _monitor, read_build_publications
from .build_explanation import MAX_BUILD_EXPLANATION
from .build_refresh import MAX_BUILD_REFRESH, _text, refresh_build_answer, verify_build_refresh
from .build_review_cli import _input, _json
from .protocol import canonical


def refresh(args, read, left, right, expected):
    with ExitStack() as files:
        return _refresh(args, read, left, right, expected, files)


def _refresh(args, read, left, right, expected, files):
    previous = _input(read, args.previous, MAX_BUILD_ANSWER, "previous answer")
    explanation = _input(read, args.explanation, MAX_BUILD_EXPLANATION, "explanation packet")
    bookmark = _json(_input(read, args.bookmark, MAX_BUILD_REFRESH, "bookmark"), "bookmark")
    journal = Path(args.journal)
    confirm = None

    def authority():
        return _json(_input(read, args.authority, MAX_BUILD_REFRESH, "authority"), "authority")

    def lookup(permission):
        nonlocal confirm
        confirm = files.enter_context(_monitor(journal))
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
        confirm()
    if args.html is not None:
        from .build_refresh_view import _page

        output = _page(result)
    elif args.text is not None:
        output = _text(result) + "\n"
    else:
        output = canonical(result)
    sys.stdout.buffer.write(output.encode())
    return 0
