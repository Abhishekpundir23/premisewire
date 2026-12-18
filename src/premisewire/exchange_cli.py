"""The host relays one fresh producer confirmation over a pair of pipes."""

import sys

from .challenge_cli import _Once
from .model import WireError
from .protocol import canonical, decode
from .review_exchange import (
    MAX_MESSAGE,
    ReviewExchange,
    verify_exchange_receipt,
    withdraw_exchange_offer,
)

_FILES = ("feed", "pending", "packets")


def commands(parsers):
    root = parsers.add_parser("exchange", help="exchange reviews between independent desks")
    ops = root.add_subparsers(dest="operation", required=True)
    for op, help_text in (
        ("offer", "publish a checked producer offer"),
        ("confirm", "answer a probe with a fresh producer check"),
        ("accept", "record an arrival or recover the receipt"),
        ("read", "open a report after fresh checks at both desks"),
        ("receipt", "recover an arrival without a producer call"),
        ("notice", "prepare a withdrawal for an original offer"),
        ("withdraw", "record an authenticated withdrawal at the recipient"),
        ("verify-withdrawal", "match the withdrawal to its request, route and original offer"),
        ("verify", "match a trusted original offer and an authenticated receipt"),
    ):
        desc = help_text
        if op in ("accept", "read"):
            desc += ". For live checks, relay the first JSON probe on stdout to the producer and return its one-line confirmation on stdin."
        parser = ops.add_parser(op, help=help_text, description=desc, allow_abbrev=False)
        if op not in ("verify", "notice"):
            parser.add_argument("database", help="this agent's own local review desk")
            for key in ("sender", "recipient", "task", "case", "reviewer", "request"):
                parser.add_argument("--" + key, action=_Once, required=True)
        if op in ("offer", "accept", "verify", "notice", "verify-withdrawal"):
            parser.add_argument("--encoding", action=_Once, choices=("json", "a2a"))
        if op in ("accept", "verify", "notice", "verify-withdrawal"):
            parser.add_argument("--offer", action=_Once, required=True, help="local offer file")
        if op in ("verify", "verify-withdrawal"):
            parser.add_argument("--receipt", action=_Once, required=True, help="file or -")
        if op == "confirm":
            parser.add_argument("--probe", action=_Once, required=True, help="file or -")
        if op == "withdraw":
            parser.add_argument("--notice", action=_Once, required=True, help="file or -")
        if op in ("offer", "accept", "confirm", "read"):
            parser.add_argument(
                "--expected", action=_Once, required=True, help="local publication digest"
            )
            for key in ("slots", *_FILES):
                parser.add_argument("--" + key, action=_Once, required=True, help="local host file")


def _emit(value):
    sys.stdout.buffer.write((canonical(value) + "\n").encode())
    sys.stdout.buffer.flush()


def _relay(probe):
    _emit(probe)
    # Only one line belongs to this transaction. The host enforces the deadline.
    return sys.stdin.buffer.readline(MAX_MESSAGE + 1)


def run(args, read_bytes):
    op = args.operation
    if op in ("accept", "verify", "notice", "verify-withdrawal"):
        if args.offer == "-":
            raise WireError("expected an offer file")
        message = read_bytes(args.offer, MAX_MESSAGE)
    if op == "verify":
        _emit(
            verify_exchange_receipt(
                message, read_bytes(args.receipt, MAX_MESSAGE), encoding=args.encoding or "json"
            )
        )
        return 0
    if op == "notice":
        _emit(withdraw_exchange_offer(message, encoding=args.encoding or "json"))
        return 0
    desk = ReviewExchange(
        args.database,
        case_id=args.case,
        reviewer=args.reviewer,
        sender=args.sender,
        recipient=args.recipient,
        task=args.task,
    )
    if op == "verify-withdrawal":
        _emit(
            desk.verify_withdrawal(
                args.request,
                message,
                read_bytes(args.receipt, MAX_MESSAGE),
                encoding=args.encoding or "json",
            )
        )
        return 0
    if op == "receipt":
        _emit(desk.receipt(args.request))
        return 0
    if op == "withdraw":
        _emit(desk.withdraw(args.request, read_bytes(args.notice, MAX_MESSAGE)))
        return 0
    if args.slots == "-":
        raise WireError("expected a trusted selection file")
    inputs = {key: getattr(args, key) for key in (*_FILES, "expected")}
    inputs["slots"] = decode(read_bytes(args.slots, 65536))
    if op == "offer":
        result = desk.offer(args.request, encoding=args.encoding or "json", **inputs)
    elif op == "confirm":
        result = desk.confirm(args.request, read_bytes(args.probe, MAX_MESSAGE), **inputs)
    elif op == "accept":
        result = desk.accept(
            args.request, message, encoding=args.encoding or "json", confirm=_relay, **inputs
        )
    elif op == "read":
        result = desk.read(args.request, confirm=_relay, **inputs)
    else:
        raise WireError("unknown exchange operation")
    _emit(result)
    return 0
