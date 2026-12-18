"""Record producer offers and recover outstanding withdrawals after restart."""

from .challenge_cli import _Once
from .exchange_cli import _emit
from .model import WireError
from .protocol import decode
from .review_exchange import MAX_MESSAGE


def commands(parsers):
    root = parsers.add_parser("outbox", help="track review offers and retry their withdrawals")
    ops = root.add_subparsers(dest="operation", required=True)
    for op, description in (
        ("issue", "record the original offer before sending it"),
        ("pending", "list withdrawals still awaiting acknowledgement"),
        ("acknowledge", "check a withdrawal reply from the authenticated recipient"),
    ):
        parser = ops.add_parser(op, help=description, allow_abbrev=False)
        parser.add_argument("database", help="existing producer review database")
        parser.add_argument("--sender", action=_Once, required=True)
        if op == "pending":
            parser.add_argument(
                "--after", type=int, action=_Once, help="exclusive sequence, restart each scan at 0"
            )
            parser.add_argument(
                "--limit", type=int, action=_Once, help="1 to 100 rows, default 100"
            )
            continue
        parser.add_argument("--recipient", action=_Once, required=True, help="trusted peer ID")
        if op == "issue":
            for key in ("task", "case", "reviewer", "request"):
                parser.add_argument("--" + key, action=_Once, required=True)
            parser.add_argument(
                "--expected", action=_Once, required=True, help="publication digest"
            )
            for key in ("slots", "feed", "pending", "packets"):
                parser.add_argument("--" + key, action=_Once, required=True, help="local host file")
            parser.add_argument("--encoding", action=_Once, choices=("json", "a2a"))
        else:
            parser.add_argument("--sequence", type=int, action=_Once, required=True)
            parser.add_argument(
                "--receipt", action=_Once, required=True, help="withdrawal reply file or -"
            )


def run(args, read_bytes):
    from .review_outbox import ReviewOutbox

    if args.database == "-":
        raise WireError("expected a local producer database")
    outbox = ReviewOutbox(args.database, sender=args.sender)
    if args.operation == "issue":
        if "-" in (args.slots, args.feed, args.pending, args.packets):
            raise WireError("expected local host files")
        result = outbox.issue(
            args.request,
            recipient=args.recipient,
            task=args.task,
            case_id=args.case,
            reviewer=args.reviewer,
            encoding=args.encoding or "json",
            expected=args.expected,
            slots=decode(read_bytes(args.slots, 65536)),
            feed=args.feed,
            pending=args.pending,
            packets=args.packets,
        )
    elif args.operation == "pending":
        result = outbox.pending(
            after=0 if args.after is None else args.after,
            limit=100 if args.limit is None else args.limit,
        )
    elif args.operation == "acknowledge":
        result = outbox.acknowledge(
            args.sequence, read_bytes(args.receipt, MAX_MESSAGE), recipient=args.recipient
        )
    else:
        raise WireError("unknown outbox operation")
    _emit(result)
    return 0
