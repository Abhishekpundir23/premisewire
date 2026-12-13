"""Operator commands for the release evidence exchange."""

import argparse
import sys

from .challenge import (
    _FIELDS,
    _MAX_WIRE,
    _STATUSES,
    answer_challenge,
    challenge_disagreement,
    challenge_seal,
    plan_challenge,
    verify_challenge,
)
from .challenge_binary import pack_challenge, unpack_challenge
from .model import WireError
from .protocol import MAX_PACKET, canonical, decode


class _Once(argparse.Action):
    """A second proposal or pin must not silently replace the first one."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} may be supplied only once")
        setattr(namespace, self.dest, values)


def commands(parsers):
    root = parsers.add_parser("challenge", help="settle a disputed verdict or earlier citation")
    ops = root.add_subparsers(dest="operation", required=True)
    for op, help_text in (
        ("seal", "pin the selected evidence independently at the observer"),
        ("plan", "request the fewest changed jobs that determine the proposed fields"),
        ("from-trial", "request only the fields disputed by both trial responses"),
        ("answer", "recompute a request and return its selected job observations"),
        ("verify", "resolve a proposal without loading the later capture"),
    ):
        cmd = ops.add_parser(op, help=help_text, allow_abbrev=False)
        if op in ("plan", "from-trial", "answer"):
            cmd.add_argument(
                "--binary", action="store_true", help="emit a compact PWQ1 request or PWW1 reply"
            )
        if op != "answer":
            cmd.add_argument("--case", action=_Once, required=True, metavar="ID")
        if op == "from-trial":
            cmd.add_argument("frozen")
            cmd.add_argument("design")
            cmd.add_argument("--expect", action=_Once, required=True, metavar="DESIGN_DIGEST")
            cmd.add_argument("--side", action=_Once, required=True, choices=["manual", "assisted"])
            cmd.add_argument(
                "--responses",
                action="append",
                required=True,
                metavar="FILE",
                help="repeat once per reviewer",
            )
            continue
        cmd.add_argument("before")
        if op != "verify":
            cmd.add_argument("after")
        if op == "seal":
            cmd.add_argument(
                "--field", action="append", choices=_FIELDS, help="default to both fields"
            )
        if op in ("answer", "verify"):
            cmd.add_argument("request")
        if op in ("plan", "verify"):
            cmd.add_argument("--status", action=_Once, choices=_STATUSES, help="proposed verdict")
            cmd.add_argument(
                "--receipt",
                action=_Once,
                choices=("current", "stale"),
                help="proposed citation judgment",
            )
        if op == "verify":
            cmd.add_argument("reply")
            cmd.add_argument("--expect", action=_Once, required=True, metavar="SEAL")
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument(
                "--latest",
                action=_Once,
                metavar="FINGERPRINT",
                help="independently checked current capture",
            )
            group.add_argument(
                "--unavailable", action="store_true", help="no current observation available"
            )


def _evaluate(args, read):
    def wire(path):
        data = read(path, _MAX_WIRE)
        return unpack_challenge(data) if data[:4] in (b"PWQ1", b"PWW1") else data

    op = args.operation
    if op == "from-trial":
        if len(args.responses) != 2:
            raise WireError("expected two trial response files")
        return challenge_disagreement(
            decode(read(args.frozen)),
            decode(read(args.design)),
            case_id=args.case,
            expected=args.expect,
            responses=[decode(read(p)) for p in args.responses],
            side=args.side,
        )
    before = decode(read(args.before))
    if op == "seal":
        return challenge_seal(
            before, decode(read(args.after)), case_id=args.case, fields=args.field or _FIELDS
        )
    if op == "answer":
        return answer_challenge(before, decode(read(args.after)), wire(args.request))
    claim = {}
    if args.status is not None:
        claim["status"] = args.status
    if args.receipt is not None:
        claim["receipt_current"] = args.receipt == "current"
    if op == "plan":
        return plan_challenge(before, decode(read(args.after)), case_id=args.case, claim=claim)
    return verify_challenge(
        before,
        wire(args.request),
        wire(args.reply),
        case_id=args.case,
        claim=claim,
        expected=args.expect,
        latest=args.latest,
    )


def run(args, read_bytes):
    used = False
    remaining = MAX_PACKET

    def read(path, maximum=MAX_PACKET):
        nonlocal used, remaining
        if path == "-":
            if used:
                raise WireError("at most one challenge input can use stdin")
            used = True
        data = read_bytes(path, min(remaining, maximum))
        remaining -= len(data)
        return data

    result = _evaluate(args, read)
    if getattr(args, "binary", False):
        sys.stdout.buffer.write(pack_challenge(result))
        return 0
    text = result if args.operation == "seal" else canonical(result)
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))
    return int(args.operation == "verify" and result["outcome"] != "agree")
