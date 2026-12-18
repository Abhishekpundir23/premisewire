"""Local review arrival commands. Only 'read' may emit answer fields."""

import sys

from .challenge_cli import _Once
from .model import WireError
from .protocol import canonical, decode

_LISTS = ("outbox", "arrivals")
_FILES = ("checkpoint", "feed", "pending", "packets")


def commands(parsers):
    root = parsers.add_parser("delivery", help="recover local review deliveries after restart")
    ops = root.add_subparsers(dest="operation", required=True)
    for op, description in (
        ("enqueue", "bind a request to one review, publication, draft and field order"),
        ("outbox", "list pending and unacknowledged requests"),
        ("deliver", "record a checked local arrival or recover the existing receipt"),
        ("arrivals", "list the recipient's historical inbox entries"),
        ("receipt", "retrieve the receipt for a recorded arrival"),
        ("acknowledge", "match a receipt and close the outbox entry"),
        ("read", "read all fields of an arrival after a fresh check"),
        ("cancel", "close a request that has not arrived"),
        ("status", "show one request's state"),
    ):
        parser = ops.add_parser(op, help=description, allow_abbrev=False)
        parser.add_argument("database", help="existing local v2 review database")
        parser.add_argument("--case", action=_Once, required=True)
        parser.add_argument(
            "--reviewer", action=_Once, required=True, help="authenticated recipient"
        )
        if op in _LISTS:
            parser.add_argument("--after", action=_Once, help="exclusive request cursor")
            parser.add_argument("--limit", type=int, action=_Once, help="1 to 256 rows, default 64")
        else:
            parser.add_argument("--request", action=_Once, required=True)
        if op == "enqueue":
            parser.add_argument(
                "--expected", action=_Once, required=True, help="publication digest"
            )
            parser.add_argument(
                "--digest", action=_Once, required=True, help="trusted draft digest"
            )
            parser.add_argument("--slots", action=_Once, required=True, help="host selection file")
        if op in ("deliver", "read"):
            for key in _FILES:
                parser.add_argument("--" + key, action=_Once, required=True, help="host file")
        if op == "acknowledge":
            parser.add_argument("--receipt", action=_Once, required=True, help="receipt file or -")


def run(args, read_bytes):
    from .review_delivery import ReviewDelivery

    desk = ReviewDelivery(args.database, case_id=args.case, reviewer=args.reviewer)
    op = args.operation
    if op == "enqueue":
        if args.slots == "-":
            raise WireError("expected a trusted selection file")
        result = desk.enqueue(
            args.request,
            expected=args.expected,
            digest=args.digest,
            slots=decode(read_bytes(args.slots, 65536)),
        )
    elif op in _LISTS:
        listing = desk.outbox if op == "outbox" else desk.arrivals
        result = listing(after=args.after, limit=64 if args.limit is None else args.limit)
    elif op in ("deliver", "read"):
        operation = desk.deliver if op == "deliver" else desk.read
        result = operation(args.request, **{key: getattr(args, key) for key in _FILES})
    elif op == "acknowledge":
        result = desk.acknowledge(args.request, decode(read_bytes(args.receipt, 1024)))
    elif op == "status":
        result = desk.status(args.request)
    elif op == "receipt":
        result = desk.receipt(args.request)
    elif op == "cancel":
        result = desk.cancel(args.request)
    else:
        raise WireError("unknown delivery operation")
    sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return 0
