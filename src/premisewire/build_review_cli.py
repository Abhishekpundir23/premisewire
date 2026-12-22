"""Read two ordered lists of local GitHub captures without publishing any state."""

import sys
from contextlib import redirect_stderr
from io import StringIO

from .challenge_cli import _Once
from .model import WireError
from .protocol import MAX_PACKET, canonical, decode


def parse_args(parser, argv):
    # argparse can echo private paths even for an unrecognized option.
    with redirect_stderr(StringIO()):
        try:
            return parser.parse_args(argv)
        except SystemExit as exc:
            if exc.code != 2:
                raise
            raise WireError(f"invalid arguments for {argv[0]}, see {argv[0]} --help") from None


def commands(parsers):
    for name, help_text in (
        ("pin-build", "record the trusted inputs for a comparison of two build histories"),
        ("review-build", "compare two build histories or verify an existing report"),
        ("answer-build", "check an archive answer to one open explanation"),
        ("explain-build", "locate a disagreement or suggest one record to check"),
    ):
        cmd = parsers.add_parser(
            name,
            help=help_text,
            description=help_text.capitalize() + ".",
            epilog="Supply each history in collection order. Use - for at most one input.",
            allow_abbrev=False,
        )
        for side in ("left", "right"):
            cmd.add_argument(
                f"--{side}",
                nargs="+",
                required=True,
                action=_Once,
                metavar="FILE",
                help=f"ordered capture-github files for the {side} desk",
            )
            if name == "pin-build":
                cmd.add_argument(
                    f"--{side}-commits",
                    action=_Once,
                    nargs=0,
                    help=f"attest that each {side} update was a single recorded local save",
                )
        if name == "answer-build":
            for option, description in (
                ("--explanation", "exact packet from explain-build"),
                ("--grant", "independently trusted permission for this question and record"),
                ("--record", "local first-publication record, opened after permission is checked"),
            ):
                cmd.add_argument(
                    option, required=True, action=_Once, metavar="FILE", help=description
                )
        if name != "pin-build":
            cmd.add_argument(
                "--expect",
                action=_Once,
                required=True,
                metavar="FILE",
                help="independently trusted context from pin-build",
            )
            cmd.add_argument(
                "--verify",
                action=_Once,
                metavar="FILE",
                help=f"verify the exact {name} packet before output",
            )
            cmd.add_argument("--text", action=_Once, nargs=0, help="explain the checked report")


def _input(read, path, limit, label):
    try:
        return read(path, limit)
    except WireError:
        raise WireError(f"{label} exceeds the remaining budget of {limit} bytes") from None
    except (OSError, ValueError):
        raise WireError(f"could not read {label}") from None


def _json(data, label):
    try:
        return decode(data)
    except WireError:
        raise WireError(f"expected valid JSON for {label}") from None


def _history(read, files, side):
    remaining = MAX_PACKET
    captures = []
    for index, path in enumerate(files, 1):
        label = f"{side} capture {index}"
        raw = _input(read, path, remaining, label)
        remaining -= len(raw)
        captures.append(_json(raw, label))
    return captures


def run(args, read):
    from .build_explanation import (
        MAX_BUILD_EXPLANATION,
        explain_build,
        render_build_explanation,
        verify_build_explanation,
    )
    from .build_review import (
        MAX_BUILD_CONTEXT,
        MAX_BUILD_REVIEW,
        MAX_CAPTURES,
        pin_build,
        render_build_review,
        review_build,
        verify_build_review,
    )

    pin = args.action == "pin-build"
    paths = args.left + args.right
    if not pin:
        paths.extend([args.expect, args.verify])
    if args.action == "answer-build":
        paths.extend([args.explanation, args.grant, args.record])
    if paths.count("-") > 1:
        raise WireError("at most one build input can use stdin")
    for files in (args.left, args.right):
        if not 2 <= len(files) <= MAX_CAPTURES:
            raise WireError(f"expected 2 to {MAX_CAPTURES} capture files per desk")

    left = _history(read, args.left, "left")
    right = _history(read, args.right, "right")
    if pin:
        context = pin_build(
            left,
            right,
            left_mode="snapshots" if args.left_commits is None else "commits",
            right_mode="snapshots" if args.right_commits is None else "commits",
        )
        packet = canonical(context).encode()
    else:
        context = _json(
            _input(read, args.expect, MAX_BUILD_CONTEXT, "build context"), "build context"
        )
        if args.action == "answer-build":
            return _answer(args, read, left, right, context)
        if args.action == "explain-build":
            create, verify, render = (
                explain_build,
                verify_build_explanation,
                render_build_explanation,
            )
            limit, label = MAX_BUILD_EXPLANATION, "explanation packet"
        else:
            create, verify, render = review_build, verify_build_review, render_build_review
            limit, label = MAX_BUILD_REVIEW, "review packet"
        if args.verify is None:
            packet = canonical(create(left, right, expected=context)).encode()
        else:
            packet = _input(read, args.verify, limit, label)
            if args.text is None:
                verify(packet, left, right, expected=context)
        if args.text is not None:
            text = render(packet, left, right, expected=context)
            packet = text.encode() + b"\n"
    sys.stdout.buffer.write(packet)
    return 0


def _answer(args, read, left, right, context):
    from .build_answer import MAX_BUILD_ANSWER, _text, answer_build, verify_build_answer
    from .build_explanation import MAX_BUILD_EXPLANATION

    explanation = _input(read, args.explanation, MAX_BUILD_EXPLANATION, "explanation packet")

    def document(path, label):
        return _json(_input(read, path, MAX_BUILD_ANSWER, label), label)

    def lookup():
        return document(args.record, "publication record")

    grant = document(args.grant, "lookup grant")
    options = dict(expected=context, grant=grant, lookup=lookup)
    if args.verify is None:
        result = answer_build(explanation, left, right, **options)
    else:
        packet = _input(read, args.verify, MAX_BUILD_ANSWER, "answer packet")
        result = verify_build_answer(packet, explanation, left, right, **options)
    output = canonical(result) if args.text is None else _text(result) + "\n"
    sys.stdout.buffer.write(output.encode())
    return 0
