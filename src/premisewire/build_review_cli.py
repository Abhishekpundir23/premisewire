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


_FOLLOWUP = ("plan-build-followup", "answer-build-followup")
_REOPEN = ("bookmark-build-followup", "refresh-build-followup")

BUILD_ACTIONS = {
    "bookmark-build-followup": "accept two verified answers using current journal permissions",
    "refresh-build-followup": "reopen a saved two-answer review under both current permissions",
    "plan-build-followup": "choose a second comparison after an uncertain build answer",
    "answer-build-followup": "check a second comparison with its own archive permission",
    "serve-build": "answer a bounded number of reads over a private local Unix socket",
    "pin-build": "record the trusted inputs for a comparison of two build histories",
    "review-build": "compare two build histories or verify an existing report",
    "answer-build": "check an archive answer to one open explanation",
    "explain-build": "locate a disagreement or suggest one record to check",
    "bookmark-build": "remember a verified archive answer for later checking",
    "refresh-build": "check an earlier answer against current permission and a live journal",
}


def commands(parsers):
    for name, help_text in BUILD_ACTIONS.items():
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
        fields = {}
        if name not in ("pin-build", "review-build", "explain-build"):
            fields["explanation"] = "exact packet from explain-build"
        if name in ("answer-build", "bookmark-build", *_FOLLOWUP):
            fields["grant"] = "independently trusted permission for this question and record"
            fields["record"] = "local first-publication record, opened after permission is checked"
        if name in ("bookmark-build", "refresh-build", *_FOLLOWUP, *_REOPEN):
            fields["previous"] = "exact answer-build packet to save or check"
        if name in ("answer-build-followup", *_REOPEN):
            fields["plan"] = "exact packet from plan-build-followup"
        if name in _REOPEN:
            fields["answer"] = "exact second reply from answer-build-followup"
            fields["next-journal"] = "second worker SQLite journal, opened only for a current plan"
        if name == "answer-build-followup":
            fields["next-grant"] = "independent permission for the planned comparison"
            fields["next-record"] = "second local publication record"
        if name in ("refresh-build", "refresh-build-followup"):
            fields["bookmark"] = "protected bookmark saved at acceptance"
        if name in ("refresh-build", "serve-build", *_REOPEN):
            fields["authority"] = "active host decision file to read before and after lookup"
            fields["journal"] = "worker SQLite journal to open read-only if permitted"
        if name == "serve-build":
            fields["channel"] = "new absolute socket path under a dedicated mode 0700 directory"
            cmd.add_argument(
                "--requests", type=int, action=_Once, help="accepted connections (1–256, default 1)"
            )
            cmd.add_argument(
                "--timeout-ms",
                type=int,
                action=_Once,
                help="idle and socket I/O deadline (1–30000, default 3000)",
            )
        for flag, description in fields.items():
            cmd.add_argument(
                f"--{flag}", required=True, action=_Once, metavar="FILE", help=description
            )
        if name != "pin-build":
            cmd.add_argument(
                "--expect",
                action=_Once,
                required=True,
                metavar="FILE",
                help="independently trusted context from pin-build",
            )
        if name not in ("pin-build", "bookmark-build", "bookmark-build-followup", "serve-build"):
            cmd.add_argument(
                "--verify",
                action=_Once,
                metavar="FILE",
                help=f"verify the exact {name} packet before output",
            )
            outputs = cmd.add_mutually_exclusive_group()
            outputs.add_argument("--text", action=_Once, nargs=0, help="explain the checked report")
            if name == "refresh-build":
                outputs.add_argument(
                    "--html", action=_Once, nargs=0, help="print a self-contained review page"
                )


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
        paths.extend([args.expect, getattr(args, "verify", None)])
    if args.action in ("answer-build", "bookmark-build", *_FOLLOWUP):
        paths.extend([args.explanation, args.grant, args.record])
    if args.action == "bookmark-build" or args.action in _FOLLOWUP:
        paths.append(args.previous)
    if args.action == "answer-build-followup":
        paths.extend([args.plan, args.next_grant, args.next_record])
        if args.record == "-":
            raise WireError("the first record must be a file for the closing check")
    if args.action in _REOPEN:
        paths.extend([args.explanation, args.previous, args.plan, args.answer])
        if args.action == "refresh-build-followup":
            paths.append(args.bookmark)
        if "-" in (args.authority, args.journal, args.next_journal):
            raise WireError("authority and both journals must be local files")
    if args.action == "refresh-build":
        paths.extend([args.explanation, args.previous, args.bookmark])
        if "-" in (args.authority, args.journal):
            raise WireError("authority and journal must be local files")
    if args.action == "serve-build":
        paths.append(args.explanation)
        if "-" in (args.authority, args.journal, args.channel):
            raise WireError("authority, journal and channel must be local paths")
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
        if args.action == "serve-build":
            return _serve(args, read, left, right, context)
        if args.action in _REOPEN:
            from .build_reopen_cli import reopen

            return reopen(args, read, left, right, context)
        if args.action == "refresh-build":
            from .build_refresh_cli import refresh

            return refresh(args, read, left, right, context)
        if args.action in ("answer-build", "bookmark-build", *_FOLLOWUP):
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
    if args.action in _FOLLOWUP:
        return _followup(args, read, document, (explanation, left, right), options)
    if args.action == "bookmark-build":
        from .build_refresh import bookmark_build_answer

        previous = _input(read, args.previous, MAX_BUILD_ANSWER, "previous answer")
        saved = bookmark_build_answer(previous, explanation, left, right, **options)
        sys.stdout.buffer.write(canonical(saved).encode())
        return 0
    if args.verify is None:
        result = answer_build(explanation, left, right, **options)
    else:
        packet = _input(read, args.verify, MAX_BUILD_ANSWER, "answer packet")
        result = verify_build_answer(packet, explanation, left, right, **options)
    output = canonical(result) if args.text is None else _text(result) + "\n"
    sys.stdout.buffer.write(output.encode())
    return 0


def _followup(args, read, document, inputs, options):
    from .build_answer import MAX_BUILD_ANSWER
    from .build_followup import (
        MAX_BUILD_FOLLOWUP,
        answer_build_followup,
        plan_build_followup,
        verify_build_followup,
        verify_build_followup_answer,
    )

    previous = _input(read, args.previous, MAX_BUILD_ANSWER, "previous answer")
    inputs = (previous, *inputs)
    create, verify = plan_build_followup, verify_build_followup
    grants = [(args.grant, options["grant"])]

    def check_grants():
        for path, pinned in grants:
            if path != "-" and canonical(document(path, "lookup grant")) != canonical(pinned):
                raise WireError("lookup grant changed during follow-up")

    def next_lookup():
        check_grants()
        record = document(args.next_record, "second publication record")
        check_grants()
        return record

    if args.action == "answer-build-followup":
        plan = _input(read, args.plan, MAX_BUILD_FOLLOWUP, "follow-up plan")
        inputs = (plan, *inputs)
        options["next_grant"] = document(args.next_grant, "second lookup grant")
        grants.append((args.next_grant, options["next_grant"]))
        options["next_lookup"] = next_lookup
        create, verify = answer_build_followup, verify_build_followup_answer
    if args.verify is None:
        result = create(*inputs, **options)
    else:
        data = _input(read, args.verify, MAX_BUILD_FOLLOWUP, "follow-up packet")
        result = verify(data, *inputs, **options)
    check_grants()
    output = canonical(result) if args.text is None else _followup_text(result) + "\n"
    sys.stdout.buffer.write(output.encode())
    return 0


def _followup_text(result):
    if "question" in result:
        q = result["question"]
        i, j = q["jobs"]
        start, end = q["interval"]
        positions = "one new position" if result["additional"] == 1 else "two new positions"
        lines = [
            f"Ask the {q['side']} desk about jobs {i} and {j} after capture {start} through capture {end}.",
            f"This needs separate permission for {positions}.",
        ]
        for relation, branch in result["outcomes"].items():
            lines.append(f"  {relation.capitalize()} → {branch['evidence']}")
    else:
        answer = result["answer"]
        finding = {
            None: "The second record is incomplete.",
            "together": "The second record shows the jobs were saved together.",
            "before": "The second record shows the lower-numbered job was saved first.",
            "after": "The second record shows the higher-numbered job was saved first.",
        }
        state = result["updated"]["evidence"]
        label = "the same" if state == "same" else state
        lines = [finding[answer], f"After both checks, evidence history is {label}."]
    lines.append("This comparison does not authorize a release.")
    return "\n".join(lines)


def _serve(args, read, left, right, context):
    from .build_channel import serve_build_worker
    from .build_explanation import MAX_BUILD_EXPLANATION, verify_build_explanation
    from .build_refresh import MAX_BUILD_REFRESH
    from .build_worker import answer_build_read

    explanation = _input(read, args.explanation, MAX_BUILD_EXPLANATION, "explanation packet")
    report = verify_build_explanation(explanation, left, right, expected=context)
    if report["question"] is None:
        raise WireError("this explanation has no open archive question")

    def authority():
        return _json(_input(read, args.authority, MAX_BUILD_REFRESH, "authority"), "authority")

    def handler(packet):
        return answer_build_read(
            packet, args.journal, explanation, left, right, expected=context, authority=authority
        )

    ms = 3000 if args.timeout_ms is None else args.timeout_ms
    if not 1 <= ms <= 30000:
        raise WireError("expected a timeout between 1 and 30000 ms")
    serve_build_worker(
        args.channel,
        handler,
        requests=1 if args.requests is None else args.requests,
        timeout=ms / 1000,
        ready=lambda: print("READY", flush=True),
    )
    return 0
