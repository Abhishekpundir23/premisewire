"""Read-only pilot commands. Only explicit command-line paths are opened."""

import sys

from .model import WireError
from .pilot import (
    _PLAN,
    _SCOPES,
    MAX_CASES,
    _plan,
    freeze_pilot,
    pilot_report,
    pilot_sheet,
    replay_pilot_case,
    review_template,
    verify_pilot_report,
)
from .protocol import MAX_PACKET, canonical, decode


def commands(parsers):
    pilot = parsers.add_parser("pilot", help="freeze and replay saved GitHub checks offline")
    ops = pilot.add_subparsers(dest="operation", required=True)
    ops.add_parser("demo", help="emit a synthetic plan with nine eligible runs and two exclusions")
    plan = ops.add_parser("plan", help="assemble a plan from saved capture-github files")
    plan.add_argument("--repository", required=True, metavar="OWNER/REPO")
    plan.add_argument("--workflow-id", type=int, required=True)
    plan.add_argument("--require", dest="required", action="append", required=True, metavar="JOB")
    plan.add_argument(
        "--pair",
        dest="pairs",
        nargs=5,
        required=True,
        action="append",
        metavar=("ID", "RUN_ID", "SHA", "BEFORE", "AFTER"),
        help="repeat for each pair of saved captures",
    )
    freeze = ops.add_parser("freeze", help="bind cases, eligibility and run groups before review")
    freeze.add_argument("plan")
    for op, description in (
        ("sheet", "prepare a worksheet without computed answers"),
        ("report", "compare both readers to optional independent reviews"),
        ("replay", "reproduce one eligible case as a GitHub comparison"),
        ("verify", "rebuild a JSON report from independent inputs"),
    ):
        cmd = ops.add_parser(op, help=description)
        cmd.add_argument("frozen")
        cmd.add_argument(
            "--expect", required=True, metavar="DIGEST", help="independently retained pilot digest"
        )
        if op == "replay":
            cmd.add_argument("case_id")
        else:
            cmd.add_argument("--scope", choices=_SCOPES, default="development")
        if op in ("report", "verify"):
            cmd.add_argument(
                "--reviews",
                action="append",
                default=[],
                metavar="FILE",
                help="repeat for separate forms with disjoint cases",
            )
        if op == "verify":
            cmd.add_argument("report")
        else:
            choices = ("json", "html", "reviews") if op == "sheet" else ("json", "html")
            cmd.add_argument("--format", choices=choices, default="json")


def _evaluate(args, read):
    if args.operation == "demo":
        from .pilot_demo import demo_plan

        return demo_plan()
    if args.operation == "plan":
        if len(args.pairs) > MAX_CASES:
            raise WireError(f"expected up to {MAX_CASES} case pairs")
        cases = []
        for key, run, sha, before, after in args.pairs:
            if not run.isascii() or not run.isdecimal() or len(run) > 16:
                raise WireError("expected an integer run ID")
            cases.append(
                dict(id=key, run_id=int(run), sha=sha, before=read(before), after=read(after))
            )
        return _plan(
            dict(
                format=_PLAN,
                repository=args.repository,
                workflow_id=args.workflow_id,
                required=args.required,
                cases=cases,
            )
        )
    if args.operation == "freeze":
        return freeze_pilot(read(args.plan))
    frozen = read(args.frozen)
    if args.operation == "replay":
        return replay_pilot_case(frozen, args.case_id, expected=args.expect)
    if args.operation == "sheet":
        result = pilot_sheet(frozen, expected=args.expect, scope=args.scope)
        return review_template(result) if args.format == "reviews" else result
    if len(args.reviews) > MAX_CASES:
        raise WireError("too many review forms")
    options = dict(
        expected=args.expect,
        scope=args.scope,
        reviews=[read(path) for path in args.reviews] or None,
    )
    if args.operation == "verify":
        checked = verify_pilot_report(read(args.report), frozen, **options)
        return dict(verified=True, pilot=checked["pilot"], scope=checked["scope"])
    return pilot_report(frozen, **options)


def input_reader(read_bytes, command):
    """Share one byte budget and at most one stdin stream across input files."""
    stdin_used = False
    remaining = MAX_PACKET

    def read(path):
        nonlocal stdin_used, remaining
        if path == "-":
            if stdin_used:
                raise WireError(f"at most one {command} input can use stdin")
            stdin_used = True
        data = read_bytes(path, remaining)
        remaining -= len(data)
        return decode(data)

    return read


def run(args, read_bytes):
    result = _evaluate(args, input_reader(read_bytes, "pilot"))
    if getattr(args, "format", None) == "html":
        if args.operation == "sheet":
            from .pilot_sheet import render_sheet as render
        elif args.operation == "replay":
            from .run_report import render_report as render
        else:
            from .pilot_report import render_report as render
        output = render(result)
    else:
        output = canonical(result) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))
    return 0
