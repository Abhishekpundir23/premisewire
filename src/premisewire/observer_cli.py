"""Local capture feed commands. No network access or implicit publication."""

import sys

from .challenge_cli import _Once
from .model import WireError
from .observer import MAX_SAMPLES, NeedFullFeed, RunObserver, build_feed, feed_delta, restore_feed
from .protocol import MAX_PACKET, canonical, decode


def commands(parsers):
    root = parsers.add_parser("observer", help="publish ordered GitHub capture histories offline")
    ops = root.add_subparsers(dest="operation", required=True)
    for op, description in (
        ("build", "validate a trusted source history in collection order"),
        ("apply", "accept a prefix using an independently trusted digest"),
        ("head", "show the latest accepted revision and history digest"),
        ("delta", "send observations after an acknowledged history"),
        ("restore", "reconstruct a complete target feed without publishing"),
        ("apply-delta", "check the cache and committed history before publishing a delta"),
    ):
        parser = ops.add_parser(op, help=description, allow_abbrev=False)
        parser.add_argument("--case", action=_Once, required=True)
        if op == "build":
            parser.add_argument("files", nargs="+", help="capture files or JSON null for an outage")
        if op in ("head", "apply", "apply-delta"):
            parser.add_argument("database", help="local v2 tracked turn database")
        if op in ("apply", "delta"):
            parser.add_argument("feed", help="complete run feed JSON path or - for stdin")
        if op == "delta":
            parser.add_argument("--since", action=_Once, required=True, help="observer head file")
        if op in ("apply-delta", "restore"):
            parser.add_argument("delta", help="run delta JSON path or - for stdin")
            parser.add_argument("--base", action=_Once, required=True, help="cached full feed")
        if op in ("apply", "apply-delta", "restore"):
            parser.add_argument(
                "--expected", action=_Once, required=True, help="trusted target digest"
            )


def _transfer(args, read_bytes):
    if args.operation == "delta":
        if args.feed == args.since == "-":
            raise WireError("only one input can use stdin")
        head = decode(read_bytes(args.since, 1024))
        if not isinstance(head, dict) or head.get("case") != args.case:
            raise WireError("expected the requested case in the observer head")
        return feed_delta(read_bytes(args.feed), since=head)
    if args.delta == args.base == "-":
        raise WireError("only one input can use stdin")
    accept = restore_feed if args.operation == "restore" else RunObserver(args.database).apply_delta
    return accept(
        read_bytes(args.delta),
        base=read_bytes(args.base),
        case_id=args.case,
        expected=args.expected,
    )


def run(args, read_bytes):
    if args.operation == "build":
        if len(args.files) > MAX_SAMPLES or args.files.count("-") > 1:
            raise WireError(f"expected at most {MAX_SAMPLES} files and at most one stdin")
        remaining = MAX_PACKET
        samples = []
        for name in args.files:
            raw = read_bytes(name, remaining)
            remaining -= len(raw)
            samples.append(decode(raw))
        result = build_feed(case_id=args.case, samples=samples)
    elif args.operation == "apply":
        result = RunObserver(args.database).apply(
            read_bytes(args.feed), case_id=args.case, expected=args.expected
        )
    elif args.operation == "head":
        result = RunObserver(args.database).head(case_id=args.case)
    else:
        try:
            result = _transfer(args, read_bytes)
        except NeedFullFeed as exc:
            print(f"premisewire: {exc}", file=sys.stderr)
            return 3
    sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return 0
