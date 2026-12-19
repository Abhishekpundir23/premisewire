"""Local capture feed commands. No network access or implicit publication."""

import sys

from .challenge_cli import _Once
from .model import WireError
from .observer import MAX_SAMPLES, NeedFullFeed, RunObserver, build_feed, feed_delta, restore_feed
from .protocol import MAX_PACKET, canonical, decode
from .recheck import MAX_REVIEWS, _assess, _batch
from .review_cause import MAX_CAUSE, MAX_CAUSES, _explain, _explain_many, _verify, _verify_many
from .review_desk import ReviewDesk
from .run_patch import feed_patch, inspect_patch, restore_patch
from .scope import _FIELDS, GRANTS

_READ_TRANSFERS = {
    "restore": restore_feed,
    "restore-patch": restore_patch,
    "inspect-patch": inspect_patch,
}
_PUBLISH_TRANSFERS = ("apply-delta", "apply-patch")
_SEND_TRANSFERS = {"delta": feed_delta, "patch": feed_patch}
_QUEUES = ("recheck-batch", "review-updates", "prepare-display")
_CAUSE_BATCHES = ("explain-reviews", "verify-causes")
_CAUSES = ("explain-review", "verify-cause", *_CAUSE_BATCHES)
_DISPLAYS = ("prepare-display", "confirm-display")
_REPORTS = ("refs", "resolve-refs", "resume-refs", "values")
_REVIEW_READS = ("mcp", "report", "destination", *_REPORTS)


def commands(parsers):
    root = parsers.add_parser("observer", help="publish ordered GitHub capture histories offline")
    ops = root.add_subparsers(dest="operation", required=True)
    save = ops.add_parser(
        "save-draft", help="save a reference draft from a trusted menu", allow_abbrev=False
    )
    for flag, help_text in (
        ("offered", "trusted menu of offered references"),
        ("draft", "reference array file or -"),
        ("checkpoint", "new checkpoint path in a private directory"),
    ):
        save.add_argument("--" + flag, action=_Once, required=True, help=help_text)
    save.add_argument("--model-json", action="store_true", help="allow extra JSON spacing")
    for op, description in (
        ("build", "validate a trusted source history in collection order"),
        ("apply", "accept a prefix using an independently trusted digest"),
        ("head", "show the latest accepted revision and history digest"),
        ("delta", "send observations after an acknowledged history"),
        ("patch", "send only changed job rows after an acknowledged history"),
        ("restore-patch", "rebuild a full feed from a checked job patch"),
        ("inspect-patch", "explain each intervening verdict, proof, job or workflow change"),
        ("apply-patch", "check a job patch and publish it against the committed prefix"),
        ("interval", "compare current checks, continuity and citation since a passing head"),
        ("policy", "evaluate or verify an approved review policy against an interval"),
        ("table", "evaluate or verify an independently approved decision table"),
        ("ledger", "keep changed answers pending until acknowledged"),
        ("rollout", "reopen changed review notes and renew the others"),
        ("contract", "evaluate the Wire side of an approved Wire and Rego policy pair"),
        ("policy-queue", "evaluate a fixed queue with repeated authority checks"),
        ("recheck", "check whether a saved review needs another question"),
        ("recheck-batch", "review multiple saved notes against one history"),
        ("review-updates", "mark new and open items since each note was displayed"),
        ("explain-review", "explain the first relevant change since a display"),
        ("verify-cause", "recompute a review explanation against independent evidence"),
        ("explain-reviews", "explain an ordered queue against one verified feed"),
        ("verify-causes", "verify an entire queue of causes or reject it"),
        ("mcp", "serve one reviewer's pending explanations over read-only MCP stdio"),
        ("report", "render one checked review and compare an optional proposed claim"),
        ("destination", "read one field immediately after a verified review change"),
        ("refs", "issue references for an ordered list of review fields"),
        ("resolve-refs", "verify a draft against the host's selection and fill every field"),
        ("resume-refs", "check a saved draft and revalidate the whole report"),
        ("values", "fill a fixed review template without a draft"),
        ("prepare-display", "prepare a review queue without marking it seen"),
        ("confirm-display", "confirm the subset displayed to one reviewer"),
        ("restore", "reconstruct a complete target feed without publishing"),
        ("apply-delta", "check the cache and committed history before publishing a delta"),
    ):
        parser = ops.add_parser(op, help=description, allow_abbrev=False)
        parser.add_argument("--case", action=_Once, required=True)
        if op in ("policy-queue", "contract", "table", "rollout", "ledger"):
            if op == "ledger":
                parser.add_argument(
                    "command", choices=("enroll", "advance", "catch-up", "pending", "acknowledge")
                )
                parser.add_argument(
                    "--ledger", action=_Once, required=True, help="private SQLite file"
                )
                parser.add_argument(
                    "--stamp",
                    action=_Once,
                    required=True,
                    help="current receipt, or ordered receipts for catch-up, or -",
                )
                parser.add_argument("--note", action=_Once, help="note ID to acknowledge")
                parser.add_argument("--ticket", action=_Once, help="current ticket for that note")
            parser.add_argument("feed", help="complete feed file or - for stdin")
            parser.add_argument(
                "--authority", action=_Once, required=True, help="live trusted approval file"
            )
            parser.add_argument(
                "--reviewer", action=_Once, required=True, help="authenticated reviewer ID"
            )
            parser.add_argument(
                "--rules",
                action=_Once,
                required=True,
                help="directory of SHA-256.pwt files"
                if op in ("table", "rollout", "ledger")
                else "directory of SHA-256.pw files",
            )
            if op == "ledger":
                continue
            if op == "rollout":
                parser.add_argument(
                    "--prior-stamp", action=_Once, required=True, help="saved table receipt or -"
                )
                parser.add_argument("--verify-report", action=_Once, help="rollout report or -")
                continue
            mode = parser.add_mutually_exclusive_group()
            mode.add_argument("--stamp", action="store_true", help="output the raw 32-byte stamp")
            mode.add_argument("--verify-stamp", action=_Once, help="stamp file or - for stdin")
            continue
        if op in ("interval", "policy"):
            parser.add_argument("feed", help="complete run feed JSON or - for stdin")
            parser.add_argument(
                "--expected", action=_Once, required=True, help="trusted target digest"
            )
            parser.add_argument(
                "--opening", action=_Once, required=True, help="passing observer head"
            )
            parser.add_argument("--grant", action=_Once, required=True, choices=GRANTS)
            mode = parser.add_mutually_exclusive_group()
            if op == "policy":
                from .interval_policy import KINDS

                parser.add_argument(
                    "--rules", action=_Once, required=True, help="approved policy file"
                )
                parser.add_argument(
                    "--policy-digest", action=_Once, required=True, help="trusted SHA-256"
                )
                parser.add_argument("--goal", action=_Once, required=True, help="derived atom")
                mode.add_argument(
                    "--send", action=_Once, choices=KINDS, help="output delivery bytes"
                )
                mode.add_argument(
                    "--verify", action=_Once, choices=KINDS, help="check a received delivery"
                )
                parser.add_argument("--message", action=_Once, help="file or - for --verify")
                continue
            mode.add_argument(
                "--wire", action="store_true", help="print an executable interval statement"
            )
            mode.add_argument(
                "--verify-wire",
                action=_Once,
                help="check a statement file or - and emit the verified local copy",
            )
            continue
        if op in _REVIEW_READS:
            parser.add_argument("feed", help="complete run feed file")
            for flag, help_text in (
                ("expected", "trusted target digest"),
                ("reviewer", "authenticated reviewer ID"),
                ("database", "existing local v2 store"),
                ("pending", "private file of pending tickets for this reviewer"),
                ("packets", "canonical review cause array file"),
            ):
                parser.add_argument("--" + flag, action=_Once, required=True, help=help_text)
            if op in _REPORTS:
                parser.add_argument(
                    "--slots", action=_Once, required=True, help="host file of note and field pairs"
                )
                if op == "resume-refs":
                    parser.add_argument("--checkpoint", action=_Once, required=True)
                    parser.add_argument(
                        "--digest", action=_Once, required=True, help="saved SHA-256"
                    )
                if op == "resolve-refs":
                    parser.add_argument(
                        "--draft", action=_Once, required=True, help="reference array file or -"
                    )
                    parser.add_argument(
                        "--model-json",
                        action="store_true",
                        help="allow JSON spacing outside the quoted references",
                    )
            if op in ("report", "destination"):
                parser.add_argument("--id", action=_Once, required=True, help="host-selected note")
            if op == "destination":
                parser.add_argument(
                    "--field", action=_Once, required=True, choices=("status", "receipt_current")
                )
            if op == "report":
                parser.add_argument(
                    "--proposal", action=_Once, help="proposed claim JSON file or -"
                )
            continue
        if op == "build":
            parser.add_argument("files", nargs="+", help="capture files or JSON null for an outage")
        if op in _CAUSES:
            batch = op in _CAUSE_BATCHES
            source = parser.add_mutually_exclusive_group(required=True)
            source.add_argument(
                "--reviews" if batch else "--note",
                dest="records",
                action=_Once,
                help="trusted array of reviewer and note pairs or -"
                if batch
                else "trusted versioned note with seen or -",
            )
            source.add_argument(
                "--pending",
                action=_Once,
                help="private array of reviewer, ID and ticket records or -"
                if batch
                else "private pending ID and ticket file or -",
            )
            parser.add_argument("--database", action=_Once, help="local v2 store for --pending")
            if op in ("verify-cause", "verify-causes"):
                parser.add_argument(
                    "--packets" if batch else "--packet",
                    dest="packet",
                    action=_Once,
                    required=True,
                    help="canonical array of review causes or -"
                    if batch
                    else "review cause JSON or -",
                )
        if op in _DISPLAYS or op in ("explain-review", "verify-cause"):
            parser.add_argument(
                "--reviewer", action=_Once, required=True, help="trusted reviewer ID"
            )
        if op == "confirm-display":
            parser.add_argument(
                "--shown",
                action=_Once,
                required=True,
                help="JSON array of shown IDs and tickets or - for stdin",
            )
        if op in ("head", "apply", *_PUBLISH_TRANSFERS, *_DISPLAYS):
            parser.add_argument("database", help="local v2 tracked turn database")
        if op in ("apply", *_SEND_TRANSFERS, "recheck", *_QUEUES, *_CAUSES):
            parser.add_argument("feed", help="complete run feed JSON path or - for stdin")
        if op in _QUEUES:
            parser.add_argument(
                "--notes",
                action=_Once,
                required=True,
                help="trusted host JSON array or - for stdin",
            )
        if op == "recheck":
            parser.add_argument(
                "--opening", action=_Once, required=True, help="original observer head"
            )
            parser.add_argument(
                "--baseline", action=_Once, required=True, help="original baseline fingerprint"
            )
            parser.add_argument("--select", action=_Once, required=True, choices=tuple(_FIELDS))
            parser.add_argument("--grant", action=_Once, required=True, choices=GRANTS)
            parser.add_argument(
                "--confirmed", action=_Once, required=True, choices=(*_FIELDS, "missing")
            )
        if op in _SEND_TRANSFERS:
            parser.add_argument("--since", action=_Once, required=True, help="observer head file")
        if op in (*_PUBLISH_TRANSFERS, *_READ_TRANSFERS):
            parser.add_argument("packet", help="run delta or patch JSON path or - for stdin")
            parser.add_argument("--base", action=_Once, required=True, help="cached full feed")
        if op in ("apply", *_PUBLISH_TRANSFERS, *_READ_TRANSFERS, "recheck", *_QUEUES, *_CAUSES):
            parser.add_argument(
                "--expected", action=_Once, required=True, help="trusted target digest"
            )


def _transfer(args, read_bytes):
    if args.operation in _SEND_TRANSFERS:
        if args.feed == args.since == "-":
            raise WireError("only one input can use stdin")
        head = decode(read_bytes(args.since, 1024))
        if not isinstance(head, dict) or head.get("case") != args.case:
            raise WireError("expected the requested case in the observer head")
        return _SEND_TRANSFERS[args.operation](read_bytes(args.feed), since=head)
    if args.packet == args.base == "-":
        raise WireError("only one input can use stdin")
    if args.operation in _READ_TRANSFERS:
        accept = _READ_TRANSFERS[args.operation]
    else:
        observer = RunObserver(args.database)
        accept = observer.apply_patch if args.operation == "apply-patch" else observer.apply_delta
    return accept(
        read_bytes(args.packet),
        base=read_bytes(args.base),
        case_id=args.case,
        expected=args.expected,
    )


def _cause(args, read_bytes):
    if (args.pending is None) != (args.database is None):
        raise WireError("use --database and --pending together")
    batch = args.operation in _CAUSE_BATCHES
    verify = args.operation in ("verify-cause", "verify-causes")
    source = args.records if args.records is not None else args.pending
    if [args.feed, source, args.packet if verify else None].count("-") > 1:
        raise WireError("only one input can use stdin")
    record = decode(read_bytes(source, 4096 * (MAX_REVIEWS if batch else 1)))
    packet = read_bytes(args.packet, MAX_CAUSES if batch else MAX_CAUSE) if verify else None
    host = dict(case_id=args.case, expected=args.expected)

    def load():
        return read_bytes(args.feed)

    if batch:

        def check_many(reviews):
            if verify:
                return _verify_many(packet, load, **host, reviews=reviews)
            return _explain_many(load, **host, reviews=reviews)

        if args.pending is None:
            return check_many(record)
        return ReviewDesk(args.database)._using_pending_many(check_many, **host, pending=record)

    host["reviewer"] = args.reviewer

    def check(note):
        if verify:
            return _verify(packet, load, **host, note=note)
        return _explain(load, **host, note=note)

    if args.pending is None:
        return check(record)
    return ReviewDesk(args.database)._using_pending(check, **host, pending=record)


def _report(args, host, read_bytes):
    from .review_refs import MAX_DRAFT, _Report, review_refs, review_values

    if args.slots == "-":
        raise WireError("expected a trusted selection file")
    slots = decode(read_bytes(args.slots, 65536))
    if args.operation == "values":
        return review_values(slots, **host)
    if args.operation == "refs":
        return review_refs(slots, **host)
    if args.operation == "resume-refs":
        from .review_checkpoint import resume_review_refs

        return resume_review_refs(args.checkpoint, args.digest, slots, **host)
    # Pin the host's selection and queue before waiting for the drafting agent.
    report = _Report(slots, **host)
    draft = read_bytes(args.draft, MAX_DRAFT)
    if args.model_json:
        from .review_draft import _compact

        draft = _compact(draft)
    return report.resolve(draft)


def _review_inputs(args, read_bytes, field, inputs):
    from pathlib import Path

    from .decision_table import MAX_TABLE

    if args.authority == "-" or args.rules == "-" or inputs.count("-") > 1:
        raise WireError("use a trusted authority file, a table directory and at most one stdin")

    def authority():
        record = decode(read_bytes(args.authority, 256 * 1024))
        if type(record) is dict and record.get("grant") == "both":
            target = record.get(field)
            if type(target) is not dict:
                raise WireError("expected a current table approval")
            if target.get("case") != args.case or target.get("reviewer") != args.reviewer:
                return {"grant": "none"}
        return record

    def load(pin):
        return read_bytes(str(Path(args.rules) / (pin + ".pwt")), MAX_TABLE)

    return authority, load


def _ledger(args, read_bytes):
    from .ledger import MAX_CATCH_UP, ReviewLedger

    if args.ledger == "-":
        raise WireError("use a private ledger file")
    receipt = (args.note, args.ticket)
    if args.command == "acknowledge":
        if None in receipt:
            raise WireError("expected --note and --ticket to acknowledge")
    elif receipt != (None, None):
        raise WireError("only acknowledge accepts --note and --ticket")
    authority, load = _review_inputs(args, read_bytes, "approval", (args.feed, args.stamp))
    ledger = ReviewLedger(args.ledger)
    limit = 32 * MAX_CATCH_UP if args.command == "catch-up" else 32
    arguments = (
        authority,
        lambda: read_bytes(args.feed),
        load,
        lambda: read_bytes(args.stamp, limit, allow_overflow=True),
    )
    if args.command == "acknowledge":
        result = ledger.acknowledge(*receipt, *arguments)
    else:
        command = {
            "enroll": ledger.enroll,
            "advance": ledger.advance,
            "catch-up": ledger.catch_up,
            "pending": ledger.pending,
        }
        result = command[args.command](*arguments)
    sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return int(result["action"] == "deny")


def _rollout_review(args, read_bytes):
    from .rollout import MAX_REPORT, _rollout

    inputs = (args.feed, args.prior_stamp, args.verify_report)
    authority, load = _review_inputs(args, read_bytes, "after", inputs)

    def proposed():
        return decode(read_bytes(args.verify_report, MAX_REPORT))

    result = _rollout(
        authority,
        lambda: read_bytes(args.feed),
        load,
        lambda: read_bytes(args.prior_stamp, 32, allow_overflow=True),
        None,
        proposed if args.verify_report is not None else None,
    )
    sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return int(result["action"] == "deny")


def _policy_queue(args, read_bytes):
    from pathlib import Path

    from .decision_table import MAX_TABLE, _table
    from .interval_policy import MAX_POLICY
    from .policy_queue import _queue
    from .review_contract import _contract

    if args.authority == "-" or args.rules == "-" or args.feed == args.verify_stamp == "-":
        raise WireError("use a trusted authority file, a policy directory and at most one stdin")

    def authority():
        record = decode(read_bytes(args.authority, 16384))
        if type(record) is dict and record.get("grant") == "both":
            if record.get("case") != args.case or record.get("reviewer") != args.reviewer:
                return {"grant": "none"}
        return record

    def load(pin):
        if args.operation == "table":
            return read_bytes(str(Path(args.rules) / (pin + ".pwt")), MAX_TABLE)
        return read_bytes(str(Path(args.rules) / (pin + ".pw")), MAX_POLICY)

    def proposed():
        return read_bytes(args.verify_stamp, 32, allow_overflow=True)

    check = {"contract": _contract, "policy-queue": _queue, "table": _table}[args.operation]
    result = check(
        authority,
        lambda: read_bytes(args.feed),
        load,
        send=args.stamp,
        read_stamp=proposed if args.verify_stamp is not None else None,
    )
    if args.stamp:
        if result is None:
            return 1
        sys.stdout.buffer.write(result)
        return 0
    sys.stdout.buffer.write((canonical(result) + "\n").encode())
    return int(result["action"] == "deny")


def run(args, read_bytes):
    if args.operation == "ledger":
        return _ledger(args, read_bytes)
    if args.operation == "rollout":
        return _rollout_review(args, read_bytes)
    if args.operation in ("policy-queue", "contract", "table"):
        return _policy_queue(args, read_bytes)

    if args.operation == "save-draft":
        from .review_checkpoint import save_review_draft
        from .review_refs import MAX_DRAFT

        if args.offered == "-":
            raise WireError("expected a trusted menu file")
        offered = decode(read_bytes(args.offered, MAX_DRAFT))
        draft = read_bytes(args.draft, MAX_DRAFT)
        print(save_review_draft(args.checkpoint, draft, offered, model_json=args.model_json))
        return 0
    if args.operation in _REVIEW_READS:
        from .review_tool import _ReviewTool, serve_reviews

        host = dict(
            feed=args.feed,
            database=args.database,
            pending=args.pending,
            packets=args.packets,
            case_id=args.case,
            expected=args.expected,
            reviewer=args.reviewer,
        )
        if args.operation == "mcp":
            serve_reviews(**host)
            return 0
        if args.operation in _REPORTS:
            result = _report(args, host, read_bytes)
            sys.stdout.buffer.write((canonical(result) + "\n").encode())
            return 0

        from .review_report import MAX_PROPOSAL, present_review

        # Bind the ticket set before waiting for a model. A changed publication,
        # confirmation or withdrawal during that wait must suppress the report.
        tool = _ReviewTool(**host)
        proposal = None
        if args.operation == "report" and args.proposal is not None:
            proposal = read_bytes(args.proposal, MAX_PROPOSAL, allow_overflow=True)
        row = tool.call("get_review_cause", {"id": args.id})
        if args.operation == "destination":
            from .review_direction import review_destination

            result = review_destination(row, args.field)
        else:
            result = present_review(row, proposal=proposal)
    elif args.operation == "build":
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
    elif args.operation == "confirm-display":
        result = ReviewDesk(args.database).confirm(
            case_id=args.case, reviewer=args.reviewer, shown=decode(read_bytes(args.shown))
        )
    elif args.operation in _CAUSES:
        result = _cause(args, read_bytes)
    elif args.operation in _QUEUES:
        if args.notes == args.feed == "-":
            raise WireError("only one input can use stdin")
        options = dict(
            case_id=args.case, expected=args.expected, notes=decode(read_bytes(args.notes))
        )

        def load():
            return read_bytes(args.feed)

        if args.operation == "prepare-display":
            result = ReviewDesk(args.database)._prepare(load, reviewer=args.reviewer, **options)
        else:
            result = _batch(load, updates=args.operation == "review-updates", **options)
    elif args.operation == "policy":
        from .interval_policy import (
            MAX_DELIVERY,
            MAX_POLICY,
            interval_decision,
            offer_interval,
            verify_interval,
        )

        if (args.verify is None) != (args.message is None):
            raise WireError("use --verify and --message together")
        if args.grant != "both":
            if args.send is None:
                sys.stdout.buffer.write(b'{"action":"deny"}\n')
            return 1
        if [args.feed, args.opening, args.rules, args.message].count("-") > 1:
            raise WireError("only one input can use stdin")
        host = dict(
            case_id=args.case,
            expected=args.expected,
            opening=decode(read_bytes(args.opening, 1024)),
            grant=args.grant,
            policy_digest=args.policy_digest,
            goal=args.goal,
        )
        rules = read_bytes(args.rules, MAX_POLICY)
        feed = read_bytes(args.feed)
        if args.send is not None:
            delivery = offer_interval(feed, rules, args.send, **host)
            if delivery is None:
                return 1
            sys.stdout.buffer.write(delivery)
            return 0
        if args.verify is not None:
            result = verify_interval(
                read_bytes(args.message, MAX_DELIVERY), feed, rules, args.verify, **host
            )
        else:
            result = interval_decision(feed, rules, **host)
    elif args.operation == "interval":
        from .review_interval import review_interval

        if args.grant != "both":
            if not args.wire and args.verify_wire is None:
                sys.stdout.buffer.write(b'{"action":"deny"}\n')
            return 1
        if [args.opening, args.feed, args.verify_wire].count("-") > 1:
            raise WireError("only one input can use stdin")
        host = dict(
            case_id=args.case,
            expected=args.expected,
            opening=decode(read_bytes(args.opening, 1024)),
            grant=args.grant,
        )
        feed = read_bytes(args.feed)
        if args.wire or args.verify_wire is not None:
            from .interval_claims import MAX_STATEMENT, interval_wire, verify_interval_wire

            if args.wire:
                program = interval_wire(feed, **host)
            else:
                program = verify_interval_wire(
                    read_bytes(args.verify_wire, MAX_STATEMENT), feed, **host
                )
            if program is None:
                return 1
            sys.stdout.buffer.write(program.encode("utf-8"))
            return 0
        result = review_interval(feed, **host)
    elif args.operation == "recheck":
        if args.opening == args.feed == "-":
            raise WireError("only one input can use stdin")
        result = _assess(
            lambda: read_bytes(args.feed),
            case_id=args.case,
            expected=args.expected,
            opening=decode(read_bytes(args.opening, 1024)),
            baseline=args.baseline,
            select=args.select,
            grant=args.grant,
            confirmed=None if args.confirmed == "missing" else args.confirmed,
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
    if args.operation == "report":
        return int(result["comparison"] in ("invalid", "mismatch"))
    if args.operation in _QUEUES:
        return int(any(row["action"] != "retain" for row in result))
    return int(args.operation == "recheck" and result["action"] != "retain")
