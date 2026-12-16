"""Exercise the agent and the host separately from local files."""

import sys

from .challenge_cli import _Once
from .clarify import MAX_MESSAGE, clarification_reply
from .intent import JUDGMENTS, QUESTIONS, propose_scope
from .model import WireError
from .protocol import MAX_PACKET, canonical, decode
from .scope import GRANTS, MAX_REQUEST, SELECTIONS, resolve_scope, scope_request
from .scope_confirm import resolve_confirmed_scope


def commands(parsers):
    root = parsers.add_parser("scope", help="ask for specific release fields under a host grant")
    ops = root.add_subparsers(dest="operation", required=True)
    reply = ops.add_parser("reply", allow_abbrev=False, help="answer one clarification question")
    reply.add_argument("choice", help="direct selection or keep, add, switch or clarify")
    reply.add_argument("question", help="canonical clarification question file or - for stdin")
    for action in ("request", "propose", "resolve", "confirm"):
        cmd = ops.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--case", action=_Once, required=True, metavar="ID")
        cmd.add_argument("--baseline", action=_Once, required=True, metavar="FINGERPRINT")
        if action == "request":
            cmd.add_argument("select", choices=SELECTIONS)
            continue
        if action == "propose":
            for item in QUESTIONS:
                cmd.add_argument("--" + item, required=True, action=_Once, choices=JUDGMENTS)
            continue
        if action == "confirm":
            cmd.add_argument("confirmed", choices=SELECTIONS, help="independent caller selection")
        cmd.add_argument("request", help="agent message or - for stdin")
        cmd.add_argument("before", help="original capture file")
        cmd.add_argument("after", help="later capture file")
        cmd.add_argument("--grant", choices=GRANTS, required=True, action=_Once)
        group = cmd.add_mutually_exclusive_group(required=True)
        group.add_argument(
            "--observe",
            action=_Once,
            metavar="FILE",
            help="read the current fingerprint after replay",
        )
        group.add_argument(
            "--latest", action=_Once, metavar="FINGERPRINT", help="replay a recorded observation"
        )
        group.add_argument("--unavailable", action="store_true")


def evidence_readers(args, read_bytes, message_size):
    """Defer both file reads until the configured field checks allow access."""

    def load():
        limit = MAX_PACKET - message_size
        a = read_bytes(args.before, limit)
        b = read_bytes(args.after, limit - len(a))
        return decode(a), decode(b)

    def latest():
        if args.observe is None:
            return args.latest
        head = read_bytes(args.observe, 65).removesuffix(b"\n").decode("ascii")
        return None if head == "unavailable" else head

    return load, latest


def run(args, read_bytes):
    if args.operation == "reply":
        record = clarification_reply(read_bytes(args.question, MAX_MESSAGE), args.choice)
    elif args.operation == "request":
        record = scope_request(args.case, args.baseline, args.select)
    elif args.operation == "propose":
        record = propose_scope(
            args.case, args.baseline, {key: getattr(args, key) for key in QUESTIONS}
        )
    else:
        if "-" in (args.before, args.after, args.observe):
            raise WireError("only the agent request can read stdin")
        request = read_bytes(args.request, MAX_REQUEST)

        load, latest = evidence_readers(args, read_bytes, len(request))
        context = dict(
            case_id=args.case, baseline=args.baseline, grant=args.grant, load=load, latest=latest
        )
        if args.operation == "confirm":
            record = resolve_confirmed_scope(request, confirmed=args.confirmed, **context)
        else:
            record = resolve_scope(request, **context)
    sys.stdout.buffer.write((canonical(record) + "\n").encode())
    return int(args.operation in ("confirm", "resolve") and record["outcome"] != "answered")
