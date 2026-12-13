"""Offline operator commands for paired trials."""

import sys

from .model import WireError
from .pilot import _SCOPES, MAX_CASES
from .pilot_cli import input_reader
from .protocol import canonical
from .trial import (
    design_trial,
    response_template,
    trial_report,
    trial_task,
    verify_trial_report,
)


def commands(parsers):
    cmd = parsers.add_parser("trial", help="compare manual and assisted reviews of a frozen pilot")
    ops = cmd.add_subparsers(dest="operation", required=True)
    design = ops.add_parser("design", help="assign each run to opposite methods for two reviewers")
    design.add_argument("frozen")
    design.add_argument("--expect", required=True, metavar="PILOT_DIGEST")
    design.add_argument(
        "--reviewer",
        action="append",
        required=True,
        metavar="ALIAS",
        help="repeat for two distinct aliases",
    )
    design.add_argument("--scope", choices=_SCOPES, default="development")
    for op, description in (
        ("task", "prepare one reviewer's task or blank responses"),
        ("report", "compare responses with separate reference labels"),
        ("verify", "rebuild a trial report from independent files"),
    ):
        sub = ops.add_parser(op, help=description, allow_abbrev=False)
        sub.add_argument("frozen")
        sub.add_argument("design")
        sub.add_argument("--expect", required=True, metavar="DESIGN_DIGEST")
        if op == "task":
            sub.add_argument("--reviewer", action="append", required=True, metavar="ALIAS")
            sub.add_argument("--format", choices=("json", "html", "responses"), default="json")
            sub.add_argument(
                "--resume",
                action="append",
                metavar="FILE",
                help="reissue HTML with this reviewer's saved attempts",
            )
            continue
        if op == "verify":
            sub.add_argument("report")
        else:
            sub.add_argument("--format", choices=("json", "html"), default="json")
        sub.add_argument(
            "--responses", action="append", default=[], metavar="FILE", help="one file per reviewer"
        )
        sub.add_argument(
            "--reference",
            action="append",
            default=[],
            metavar="FILE",
            help="independent pilot review labels without times",
        )
        sub.add_argument(
            "--observed",
            action="store_true",
            help="attest that timings are from actual reviewer sessions and enable estimates",
        )


def _evaluate(args, read):
    pilot = read(args.frozen)
    if args.operation == "design":
        return design_trial(pilot, expected=args.expect, reviewers=args.reviewer, scope=args.scope)
    design = read(args.design)
    if args.operation == "task":
        if len(args.reviewer) != 1:
            raise WireError("issue a task for exactly one reviewer")
        t = trial_task(pilot, design, expected=args.expect, reviewer=args.reviewer[0])
        return response_template(t) if args.format == "responses" else t
    if len(args.responses) > 2 or len(args.reference) > MAX_CASES:
        raise WireError("too many trial responses or reference files")
    options = dict(
        expected=args.expect,
        responses=[read(p) for p in args.responses] or None,
        reference=[read(p) for p in args.reference] or None,
        observed=args.observed,
    )
    if args.operation == "verify":
        result = verify_trial_report(read(args.report), pilot, design, **options)
        return dict(verified=True, design=result["design"], observed=result["observed"])
    return trial_report(pilot, design, **options)


def run(args, read_bytes):
    read = input_reader(read_bytes, "trial")
    if (
        args.operation == "task"
        and args.resume
        and (args.format != "html" or len(args.resume) != 1)
    ):
        raise WireError("resume requires one prior file and --format html")
    result = _evaluate(args, read)
    if getattr(args, "format", None) == "html":
        if args.operation == "task":
            from .trial_task import render_task

            if args.resume:
                prior = read(args.resume[0])
                if not isinstance(prior, dict):
                    raise WireError("expected a prior response file")
                output = render_task(result, resume=prior)
            else:
                output = render_task(result)
        else:
            from .trial_report import render_report

            output = render_report(result)
    else:
        output = canonical(result) + "\n"
    sys.stdout.buffer.write(output.encode("utf-8"))
    return 0
