"""Operator commands. Only the question and reply cross the agent boundary."""

import sys
import time

from .challenge_cli import _Once
from .clarify import ANCHORS, MAX_MESSAGE, MODES
from .model import WireError
from .protocol import canonical
from .scope import GRANTS, SELECTIONS
from .scope_cli import evidence_readers
from .tracked import TrackedTurnStore
from .turns import TurnStore


def commands(parsers):
    _configure(parsers.add_parser("turns", help="manage local clarification turns across workers"))
    _configure(
        parsers.add_parser("tracked", help="check evidence revisions at commit"), tracked=True
    )


def _configure(root, *, tracked=False):
    ops = root.add_subparsers(dest="operation", required=True)
    if tracked:
        for op, text in (
            ("publish", "advance a case to a trusted observation or outage"),
            ("head", "show the latest local observation for a case"),
        ):
            cmd = ops.add_parser(op, help=text, allow_abbrev=False)
            cmd.add_argument("database")
            cmd.add_argument("--case", action=_Once, required=True)
            if op == "publish":
                cmd.add_argument("--revision", type=int, action=_Once, required=True)
                publication = cmd.add_mutually_exclusive_group(required=True)
                publication.add_argument("--fingerprint", action=_Once, metavar="SHA256")
                publication.add_argument("--unavailable", action="store_true")
    for action, description in (
        ("init", "create a new local store"),
        ("issue", "open a new question, optionally replacing a live turn"),
        ("status", "recover host state without the answer"),
        ("close", "stop a pending or claimed turn"),
        ("restrict", "reduce the host grant"),
        ("finish", "consume one reply under independent confirmation"),
    ):
        cmd = ops.add_parser(action, help=description, allow_abbrev=False)
        cmd.add_argument("database", help="trusted local turn database")
        if action == "init":
            continue
        cmd.add_argument("--session", action=_Once, required=True, help="host session ID")
        cmd.add_argument("--turn", action=_Once, required=True, help="host turn ID")
        if action in ("issue", "restrict"):
            cmd.add_argument("--grant", action=_Once, required=True, choices=GRANTS)
        if action == "issue":
            cmd.add_argument("--case", action=_Once, required=True)
            cmd.add_argument("--baseline", action=_Once, required=True, metavar="FINGERPRINT")
            cmd.add_argument("--observed", action=_Once, required=True, metavar="FINGERPRINT")
            cmd.add_argument("--anchor", action=_Once, required=True, choices=ANCHORS)
            cmd.add_argument("--mode", action=_Once, required=True, choices=MODES)
            cmd.add_argument("--ttl-seconds", type=int, action=_Once, required=True)
            cmd.add_argument("--replaces", action=_Once, metavar="OLD_TURN")
            if tracked:
                cmd.add_argument("--revision", type=int, action=_Once, required=True)
        elif action == "close":
            cmd.add_argument("reason", choices=("cancelled", "skipped", "unsupported"))
        elif action == "finish":
            cmd.add_argument("reply", help="agent reply file or - for stdin")
            cmd.add_argument("before", help="original capture")
            cmd.add_argument("after", help="later capture")
            cmd.add_argument("--confirmed", action=_Once, required=True, choices=SELECTIONS)
            cmd.add_argument(
                "--observe",
                action=_Once,
                required=True,
                metavar="FILE",
                help="read current fingerprint or unavailable after loading captures",
            )


def run(args, read_bytes):
    tracked = args.action == "tracked"
    authority = TrackedTurnStore if tracked else TurnStore
    if args.operation == "init":
        authority.create(args.database)
        sys.stdout.buffer.write((canonical({"created": True}) + "\n").encode())
        return 0

    store = authority(args.database)
    if args.operation in ("head", "publish"):
        if args.operation == "publish":
            head = store.publish(
                case_id=args.case, revision=args.revision, fingerprint=args.fingerprint
            )
        else:
            head = store.head(case_id=args.case)
        sys.stdout.buffer.write((canonical(head) + "\n").encode())
        return 0
    key = dict(session=args.session, turn=args.turn)
    code = 0
    if args.operation == "issue":
        record = store.issue(
            **key,
            case_id=args.case,
            baseline=args.baseline,
            observed=args.observed,
            anchor=args.anchor,
            mode=args.mode,
            grant=args.grant,
            replaces=args.replaces,
            revision=args.revision if tracked else None,
            expires_at=time.time_ns() // 1_000_000 + 1000 * args.ttl_seconds,
        )
    elif args.operation == "status":
        record = store.status(**key)
    elif args.operation == "restrict":
        record = dict(state=store.restrict(**key, grant=args.grant))
        code = int(record["state"] not in ("pending", "claimed", "revoked"))
    elif args.operation == "close":
        record = dict(state=store.close(**key, reason=args.reason))
        code = int(record["state"] != args.reason)
    else:
        if "-" in (args.before, args.after, args.observe):
            raise WireError("only the reply can read stdin")
        # Preserve one byte of overflow so the claim consumes oversized replies too.
        wire = read_bytes(args.reply, MAX_MESSAGE, allow_overflow=True)
        load, latest = evidence_readers(args, read_bytes, len(wire))
        record = store.finish(wire, **key, confirmed=args.confirmed, load=load, latest=latest)
        code = int(record["outcome"] != "answered")
    sys.stdout.buffer.write((canonical(record) + "\n").encode())
    return code
