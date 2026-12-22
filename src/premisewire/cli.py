"""Command line. JSON on stdout, diagnostics on stderr, no in-place document edits."""

import argparse
import sys
from pathlib import Path

from . import (
    WireError,
    __version__,
    canonical,
    check_followup,
    cursor,
    digest,
    evaluate,
    explain_transition,
    impact,
    investigate,
    issue_checkpoint,
    load_packet,
    pack,
    packet,
    parse,
    render,
    review,
    trace_changes,
    trace_visibility,
    verify_changes,
    verify_visibility,
)
from .checkpoint import MAX_CHECKPOINT, SCOPES
from .followup import PROPOSALS
from .protocol import MAX_BYTES, MAX_PACKET, decode
from .receipt import receipt, verify
from .studio import SAMPLES, sample


def _read_bytes(path, limit=MAX_BYTES, *, allow_overflow=False):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 1)
    else:
        with Path(path).open("rb") as stream:
            data = stream.read(limit + 1)
    if len(data) > limit and not allow_overflow:
        raise WireError(f"input exceeds {limit} bytes")
    return data


def _read(path, limit=MAX_BYTES):
    return _read_bytes(path, limit).decode("utf-8")


def _network_commands(commands):
    for action, help_text in (
        ("network", "evaluate a network of agent decisions"),
        ("mcp-trace", "serve one read-only network comparison over MCP stdio"),
        ("trace", "find stale decisions across two versions of a network"),
        ("why-network", "explain a changed decision using original inputs across agents"),
        ("verify-trace", "replay a trace against two trusted network sources"),
        ("followup", "check a review step for a previously supported recommendation"),
        ("reply", "bind a checked follow-up to the evidence at review time"),
        ("verify-reply", "recheck a delayed reply against the latest evidence"),
    ):
        cmd = commands.add_parser(action, help=help_text)
        if action == "network":
            cmd.add_argument("file", help=".pwn source or - for stdin")
        elif action == "reply":
            cmd.add_argument("before", help="trusted baseline .pwn source")
            cmd.add_argument("reviewed", help="trusted .pwn source at review time")
        elif action == "verify-reply":
            cmd.add_argument("file", help="canonical reply JSON or - for stdin")
            cmd.add_argument("--before", required=True, help="trusted baseline .pwn source")
            cmd.add_argument("--reviewed", required=True, help="trusted .pwn source at review")
            cmd.add_argument("--latest", required=True, help="trusted .pwn source at delivery")
            cmd.add_argument("--expect-latest", help="independent latest network fingerprint")
            cmd.add_argument(
                "--reviewed-unavailable",
                action="append",
                default=[],
                metavar="NODE",
                help="source unavailable at review time, repeat as needed",
            )
        elif action in ("verify-trace", "followup"):
            cmd.add_argument("file", help="trace JSON or - for stdin")
            cmd.add_argument("--before", required=True, help="trusted earlier .pwn source")
            cmd.add_argument("--after", required=True, help="trusted later .pwn source")
        else:
            cmd.add_argument("before", help="earlier .pwn source")
            cmd.add_argument("after", help="later .pwn source extending all earlier histories")
        if action == "trace":
            cmd.add_argument("--format", choices=("json", "html"), default="json")
            cmd.add_argument(
                "--fail-on-review",
                action="store_true",
                help="exit 1 when any earlier decision needs review",
            )
        elif action == "mcp-trace":
            cmd.add_argument("--reply-for", metavar="NODE", help="expose one host-selected reply")
            cmd.add_argument("--request", help="request ID for --reply-for")
        elif action in ("reply", "verify-reply"):
            cmd.add_argument("node", help="expected decision being reviewed")
            cmd.add_argument("--request", required=True, help="host-assigned request identifier")
        elif action == "followup":
            cmd.add_argument("node", help="previously supported decision to check")
            cmd.add_argument(
                "--proposed", choices=PROPOSALS, help="exit 1 if this suggestion differs"
            )
        elif action == "why-network":
            cmd.add_argument("node", help="name of the decision to explain")
        cmd.add_argument(
            "--unavailable",
            action="append",
            default=[],
            metavar="NODE",
            help="withhold this node in the latest snapshot, repeat as needed",
        )


def _archive_commands(commands):
    archive = commands.add_parser("archive", help="verify and retain historical acceptances")
    ops = archive.add_subparsers(dest="operation", required=True)
    for name, help_text in (
        ("verify", "replay an acceptance against trusted historical evidence"),
        ("assess", "compare an archived review with a trusted current publication"),
        ("present", "display a checked decision and compare an optional agent claim"),
        ("mcp", "serve one checked decision on read-only MCP stdio"),
        ("record", "verify and archive an authority decision once"),
        ("get", "look up the original archived decision"),
        ("ack", "recover an archive acknowledgement"),
    ):
        cmd = ops.add_parser(name, help=help_text)
        if name in ("get", "ack", "record"):
            cmd.add_argument("database", help="path to a separate acceptance log")
        cmd.add_argument("--authority", required=True)
        cmd.add_argument("--destination", required=True)
        cmd.add_argument("--request", required=True)
        if name == "present":
            cmd.add_argument("--proposal", help="optional canonical claim JSON file or -")
        if name in ("assess", "present", "mcp"):
            live = cmd.add_mutually_exclusive_group(required=True)
            live.add_argument("--latest", help="trusted current network from the same authority")
            live.add_argument(
                "--unreachable", action="store_true", help="no current authority read"
            )
            cmd.add_argument("--latest-revision", type=int, help="required with --latest")
            cmd.add_argument("--latest-unavailable", action="append", default=[], metavar="NODE")
            cmd.add_argument("--expect-latest", help="independent latest fingerprint")
        if name not in ("get", "ack"):
            cmd.add_argument("file", help="canonical acceptance JSON or -")
            cmd.add_argument("--node", required=True)
            cmd.add_argument(
                "--revision", type=int, required=True, help="independent publication revision"
            )
            cmd.add_argument("--before", required=True, help="trusted baseline")
            cmd.add_argument("--reviewed", required=True, help="trusted review document")
            cmd.add_argument("--accepted", required=True, help="trusted document at acceptance")
            cmd.add_argument("--reviewed-unavailable", action="append", default=[], metavar="NODE")
            cmd.add_argument(
                "--unavailable",
                action="append",
                default=[],
                metavar="NODE",
                help="node unavailable at acceptance",
            )


def _inbox_commands(commands):
    authority = commands.add_parser(
        "issue-checkpoint", help="read an independent authority checkpoint for a target"
    )
    authority.add_argument("file", help="trusted network document or -")
    authority.add_argument("node", help="expected target node")
    authority.add_argument("--scope", choices=SCOPES, default="dependencies")
    authority.add_argument("--epoch", type=int, help="authority counter for ordered requests")
    authority.add_argument("--unavailable", action="append", default=[], metavar="NODE")
    inbox = commands.add_parser("inbox", help="record verified replies in a local SQLite file")
    ops = inbox.add_subparsers(dest="operation", required=True)
    for name, help_text in (
        ("publish", "install a trusted checkpoint, starting at revision 0"),
        ("checkpoint", "read the installed revision and fingerprint"),
        ("register", "remember a pending request for the installed snapshot"),
        ("deliver", "check a reply and complete a request once"),
        ("status", "look up a request and its historical completion"),
        ("pending", "recover outstanding request IDs and review fingerprints"),
        ("outbox", "list completed reviews awaiting acknowledgement"),
        ("acceptance", "recover a past decision made at this authority"),
        ("unconfirmed", "list decisions awaiting archive confirmation"),
        ("confirm", "confirm an authenticated archive acknowledgement"),
        ("prepare-notice", "recheck a queued review before transmission"),
        ("receive-notice", "check and record a notification at its destination"),
        ("notice-ack", "recover an acknowledgement without reprocessing a notice"),
        ("acknowledge", "confirm an authenticated recipient's saved decision"),
        ("notice-retirement", "look up a recipient's permanently superseded request"),
        ("retire-notice", "stop retries after authenticated retirement by the recipient"),
    ):
        cmd = ops.add_parser(name, help=help_text)
        cmd.add_argument("database", help="path to a local inbox database")
        if name in (
            "publish",
            "deliver",
            "receive-notice",
            "acknowledge",
            "retire-notice",
            "confirm",
        ):
            cmd.add_argument(
                "file", help="network document" if name == "publish" else "canonical JSON or -"
            )
        if name in ("publish", "deliver", "receive-notice"):
            cmd.add_argument("--expect-revision", type=int, required=name == "publish")
        if name == "receive-notice":
            cmd.add_argument("--checkpoint", help="canonical JSON from an independent authority")
        if name == "prepare-notice":
            cmd.add_argument("--wire", action="store_true", help="emit only a ready notice")
        if name == "register":
            cmd.add_argument("before")
            cmd.add_argument("reviewed")
            cmd.add_argument("node")
            cmd.add_argument("--replaces", metavar="ID", help="close a pending request atomically")
            cmd.add_argument(
                "--guard", choices=SCOPES, help="require this checkpoint scope on receipt"
            )
            cmd.add_argument(
                "--ordered", action="store_true", help="remember the highest authority epoch seen"
            )
            cmd.add_argument(
                "--authority", help="name of this publication authority, requires --archive"
            )
            route = cmd.add_mutually_exclusive_group()
            route.add_argument(
                "--archive",
                metavar="DESTINATION",
                help="archive a historical decision, requires --authority",
            )
            route.add_argument(
                "--notify", metavar="DESTINATION", help="queue a notice on completion"
            )
            route.add_argument("--receive", metavar="DESTINATION", help="require a matching notice")
        if name in ("publish", "register"):
            cmd.add_argument("--unavailable", action="append", default=[], metavar="NODE")
        if name not in ("publish", "checkpoint", "pending", "outbox", "unconfirmed"):
            cmd.add_argument("--request", required=True, help="host-selected request ID")
        if name in ("pending", "outbox", "unconfirmed"):
            cmd.add_argument("--after", metavar="ID")
            cmd.add_argument("--limit", type=int, default=100)


def _parser():
    parser = argparse.ArgumentParser(
        prog="premisewire", description="Share, query and replay agent evidence"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)
    _network_commands(commands)
    _inbox_commands(commands)
    _archive_commands(commands)
    from .build_review_cli import commands as build_review_commands
    from .challenge_cli import _Once
    from .challenge_cli import commands as challenge_commands
    from .delivery_cli import commands as delivery_commands
    from .exchange_cli import commands as exchange_commands
    from .journal_cli import commands as journal_commands
    from .observer_cli import commands as observer_commands
    from .outbox_cli import commands as outbox_commands
    from .pilot_cli import commands as pilot_commands
    from .scope_cli import commands as scope_commands
    from .trial_cli import commands as trial_commands
    from .turns_cli import commands as turns_commands

    build_review_commands(commands)
    challenge_commands(commands)
    delivery_commands(commands)
    exchange_commands(commands)
    journal_commands(commands)
    observer_commands(commands)
    outbox_commands(commands)
    pilot_commands(commands)
    scope_commands(commands)
    trial_commands(commands)
    turns_commands(commands)
    diff = commands.add_parser(
        "table-diff", help="compare approved release tables over all 27 inputs", allow_abbrev=False
    )
    for side in ("before", "after"):
        diff.add_argument(side, help=f"{side} table file")
        diff.add_argument(
            f"--{side}-approval",
            action=_Once,
            required=True,
            help=f"trusted {side} binding JSON file",
        )
    for action, help_text in (
        ("from-github", "convert a gh run view export to an evidence document"),
        ("capture-github", "capture required checks from a specific GitHub run attempt"),
    ):
        ingest = commands.add_parser(action, help=help_text)
        ingest.add_argument("file", help="JSON path or - for stdin")
        ingest.add_argument("--sha", required=True, help="expected commit SHA")
        ingest.add_argument(
            "--require",
            action="append",
            required=True,
            help="exact job name, repeat for each required job",
        )
    compare = commands.add_parser("compare-github", help="trace changes between two captures")
    compare.add_argument("before", help="earlier capture-github JSON")
    compare.add_argument("after", help="later capture-github JSON")
    compare.add_argument("--receipt", help="verify a saved checks.pass receipt against before")
    compare.add_argument("--format", choices=("json", "html"), default="json")
    compare.add_argument(
        "--fail-on-stale", action="store_true", help="exit 1 when the old receipt is stale"
    )
    validate = commands.add_parser(
        "verify-github", help="recompute a comparison against two trusted capture fingerprints"
    )
    validate.add_argument("file", help="received compare-github JSON")
    validate.add_argument("--before", required=True, help="trusted earlier capture fingerprint")
    validate.add_argument("--after", required=True, help="trusted later capture fingerprint")
    transition = commands.add_parser(
        "transition", help="explain which input changes together give a new verdict"
    )
    transition.add_argument("before", help="earlier .pw source")
    transition.add_argument(
        "after", help="later .pw source with the same session, rules and permissions"
    )
    transition.add_argument("goal")
    for action, help_text in (
        ("changes", "trace changes in one goal across a growing history"),
        ("verify-changes", "replay a change report against two trusted snapshots"),
    ):
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument("before", help="earlier .pw snapshot")
        cmd.add_argument("after", help="later .pw snapshot extending the same history")
        cmd.add_argument("goal", help="unsigned atom to follow")
        if action == "verify-changes":
            cmd.add_argument("report", help="change report JSON")
        cmd.add_argument(
            "--order",
            metavar="FILE",
            help="JSON list of new event ids in arrival order (default explores all orders)",
        )
    for action, help_text in (
        ("visibility", "trace decisions at recorded receiver boundaries"),
        ("verify-visibility", "verify the decisions available after each receiver commit"),
    ):
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument("before", help="earlier .pw snapshot")
        cmd.add_argument("after", help="later .pw snapshot extending the same history")
        cmd.add_argument("goal", help="unsigned atom to follow")
        cmd.add_argument("boundaries", help="trusted JSON list of commit or gap groups")
        if action == "verify-visibility":
            cmd.add_argument("report", help="visibility report JSON")
    examples = commands.add_parser("example", help="print a bundled document")
    examples.add_argument(
        "name", choices=[s[1] for s in SAMPLES] + ["visit"], default="release", nargs="?"
    )
    examples.add_argument(
        "--proposal", action="store_true", help="print the matching draft JSON for visit"
    )
    studio = commands.add_parser("studio", help="launch the local replay workbench")
    studio.add_argument("--port", type=int, default=8742)
    studio.add_argument("--open", action="store_true", help="open in the default browser")
    for action, help_text in (
        ("check", "validate a document and print its fingerprint"),
        ("impact", "find single withdrawals that change a goal"),
        ("investigate", "suggest the next input to check and compare hypothetical outcomes"),
        ("review", "preview proposed readings and corrections without changing evidence"),
        ("ask", "explain an unsigned goal"),
        ("receipt", "capture the active evidence behind a goal"),
        ("verify", "compare a saved receipt against the current document"),
        ("cursor", "export a synchronization checkpoint"),
        ("send", "export a full packet or a suffix"),
        ("merge", "merge a packet and print a new document"),
        ("mcp", "serve a read-only document using MCP on stdio"),
    ):
        cmd = commands.add_parser(action, help=help_text)
        cmd.add_argument("file", help="path to a .pw source file")
        if action not in ("mcp", "merge"):
            cmd.add_argument("--step", type=int, help="use only the first N events")
        if action in ("ask", "impact", "investigate", "receipt", "verify"):
            cmd.add_argument("goal")
        if action == "investigate":
            cmd.description = (
                "Compare hypothetical answers for the next unresolved input. "
                "Read the current verdict in status. No changes to evidence."
            )
            cmd.add_argument(
                "--unavailable",
                action="append",
                default=[],
                metavar="ATOM",
                help="hold an inconclusive input fixed for this inquiry, repeat as needed",
            )
        if action in ("review", "mcp"):
            field = "proposal" if action == "review" else "--proposal"
            cmd.add_argument(field, help="JSON proposal for this evidence snapshot")
            cmd.add_argument("--decisions", help="JSON reviewer choices bound to this proposal")
        if action == "verify":
            cmd.add_argument("receipt_file")
        if action == "send":
            cmd.add_argument(
                "--binary", action="store_true", help="write a compact PWB1 packet to stdout"
            )
            cmd.add_argument("--since", help="JSON cursor file")
        if action == "merge":
            cmd.add_argument("packet_file")
            cmd.add_argument(
                "--writer",
                action="append",
                required=True,
                help="allowed writer for new events, repeat as needed",
            )
    return parser


def _review_files(args):
    if args.proposal is None:
        if args.decisions is not None:
            raise WireError("--decisions requires --proposal")
        return None, None
    proposal = decode(_read(args.proposal))
    if not isinstance(proposal, dict):
        raise WireError("expected a review proposal object")
    decisions = None
    if args.decisions is not None:
        decisions = decode(_read(args.decisions))
        if not isinstance(decisions, dict):
            raise WireError("expected a review decisions object")
    return proposal, decisions


def _write_network_json(value):
    # Readers compare canonical bytes. Avoid platform newline translation,
    # byte order marks and terminal-specific text encodings on the wire.
    sys.stdout.buffer.write(canonical(value).encode("utf-8") + b"\n")


def _archive_run(args):
    from .acceptance import MAX_ACCEPTANCE, AcceptanceLog, verify_acceptance

    route = dict(authority=args.authority, destination=args.destination, request=args.request)
    if args.operation in ("get", "ack"):
        log = AcceptanceLog(args.database)
        read = log.get if args.operation == "get" else log.ack
        result = read(**route)
        if result is None:
            return 1
    else:
        inputs = [
            args.file,
            args.before,
            args.reviewed,
            args.accepted,
            getattr(args, "latest", None),
            getattr(args, "proposal", None),
        ]
        if args.operation == "mcp" and "-" in inputs:
            raise WireError("archive mcp reserves stdin for protocol messages")
        if inputs.count("-") > 1:
            raise WireError("at most one archive input can use stdin")
        wire = _read_bytes(args.file, MAX_ACCEPTANCE)
        trusted = dict(
            **route,
            node=args.node,
            revision=args.revision,
            before=_read(args.before),
            reviewed=_read(args.reviewed),
            accepted=_read(args.accepted),
            reviewed_unavailable=args.reviewed_unavailable,
            unavailable=args.unavailable,
        )
        if args.operation in ("assess", "present", "mcp"):
            trusted.update(
                latest=None if args.unreachable else _read(args.latest),
                latest_revision=args.latest_revision,
                latest_unavailable=args.latest_unavailable,
                expected_latest=args.expect_latest,
            )
            if args.operation == "mcp":
                from .mcp import serve_brief

                serve_brief(wire, **trusted)
                return 0
            if args.operation == "present":
                from .brief import MAX_CLAIM, present_acceptance

                # Keep a single overflow byte. An oversize claim is invalid
                # but must not suppress the independent checked decision.
                proposal = (
                    _read_bytes(args.proposal, MAX_CLAIM, allow_overflow=True)
                    if args.proposal is not None
                    else None
                )
                result = present_acceptance(wire, proposal=proposal, **trusted)
            else:
                from .temporal import assess_acceptance

                result = assess_acceptance(wire, **trusted)
        elif args.operation == "verify":
            result = {
                **route,
                "revision": args.revision,
                "at_acceptance": verify_acceptance(wire, **trusted),
            }
        else:
            result = AcceptanceLog(args.database).record(wire, **trusted)
            _write_network_json(result)
            return int(result["outcome"] != "archived")
    _write_network_json(result)
    return 0


def _inbox_run(args):
    from .inbox import ReplyInbox
    from .reply import MAX_REPLY

    inbox = ReplyInbox(args.database)
    op = args.operation
    if op == "publish":
        result = inbox.publish(
            _read(args.file), expected_revision=args.expect_revision, unavailable=args.unavailable
        )
    elif op == "checkpoint":
        result = inbox.checkpoint()
    elif op == "register":
        if args.before == args.reviewed == "-":
            raise WireError("at most one registration input can use stdin")
        result = inbox.register(
            _read(args.before),
            _read(args.reviewed),
            args.node,
            request=args.request,
            unavailable=args.unavailable,
            replaces=args.replaces,
            notify=args.notify,
            receive=args.receive,
            guard=args.guard,
            ordered=args.ordered,
            authority=args.authority,
            archive=args.archive,
        )
    elif op in ("deliver", "receive-notice"):
        if op == "receive-notice" and args.checkpoint == args.file == "-":
            raise WireError("only one of notice and checkpoint can use stdin")
        wire = _read_bytes(args.file, MAX_REPLY)
        if op == "deliver":
            result = inbox.deliver(
                wire, request=args.request, expected_revision=args.expect_revision
            )
        else:
            pin = None if args.checkpoint is None else _read_bytes(args.checkpoint, MAX_CHECKPOINT)
            result = inbox.receive_notice(
                wire, request=args.request, expected_revision=args.expect_revision, checkpoint=pin
            )
        _write_network_json(result)
        return int(result["outcome"] != "recorded")
    elif op in ("pending", "outbox", "unconfirmed"):
        page = {"pending": inbox.pending, "outbox": inbox.outbox, "unconfirmed": inbox.unconfirmed}[
            op
        ]
        result = page(after=args.after, limit=args.limit)
    elif op == "prepare-notice":
        result = inbox.prepare_notice(args.request)
        if args.wire:
            if result["notice"] is None:
                print(f"premisewire: notice is {result['state']}", file=sys.stderr)
                return 1
            _write_network_json(result["notice"])
        else:
            _write_network_json(result)
        return int(result["notice"] is None)
    elif op == "confirm":
        result = inbox.confirm(_read_bytes(args.file, MAX_REPLY), request=args.request)
    elif op in ("notice-ack", "notice-retirement", "acceptance"):
        lookup = {
            "notice-ack": inbox.notice_ack,
            "notice-retirement": inbox.notice_retirement,
            "acceptance": inbox.acceptance,
        }[op]
        result = lookup(args.request)
        if result is None:
            return 1
    elif op in ("acknowledge", "retire-notice"):
        resolve = inbox.acknowledge if op == "acknowledge" else inbox.retire_notice
        result = resolve(_read_bytes(args.file, MAX_REPLY), request=args.request)
    else:
        result = inbox.status(args.request)
    _write_network_json(result)
    return 0


def _reply_run(args):
    from .reply import MAX_REPLY, issue_reply, verify_reply

    sources = [args.before, args.reviewed]
    if args.action == "verify-reply":
        sources.extend([args.file, args.latest])
    if sources.count("-") > 1:
        raise WireError("at most one reply input can use stdin")
    before, reviewed = _read(args.before), _read(args.reviewed)
    if args.action == "reply":
        result = issue_reply(
            before, reviewed, args.node, request=args.request, unavailable=args.unavailable
        )
        _write_network_json(result)
        return 0
    checked = verify_reply(
        _read_bytes(args.file, MAX_REPLY),
        args.node,
        request=args.request,
        before=before,
        reviewed=reviewed,
        latest=_read(args.latest),
        reviewed_unavailable=args.reviewed_unavailable,
        unavailable=args.unavailable,
        expected_latest=args.expect_latest,
    )
    _write_network_json(checked)
    return int(not checked["current"])


def _network_run(args):
    from .network import capture_network, explain_network, trace_network, verify_trace

    if args.action == "network":
        _write_network_json(capture_network(_read(args.file), unavailable=args.unavailable))
        return 0
    if args.action == "mcp-trace":
        from .mcp import serve_trace

        if "-" in (args.before, args.after):
            raise WireError("MCP reserves standard input, specify two local files")
        serve_trace(
            _read(args.before),
            _read(args.after),
            unavailable=args.unavailable,
            reply_for=args.reply_for,
            request=args.request,
        )
        return 0
    if (args.before, args.after, getattr(args, "file", None)).count("-") > 1:
        raise WireError("at most one network input can use stdin")
    before, after = _read(args.before), _read(args.after)
    if args.action == "why-network":
        _write_network_json(explain_network(before, after, args.node, unavailable=args.unavailable))
        return 0
    if args.action == "followup":
        step = check_followup(
            decode(_read(args.file)),
            args.node,
            before=before,
            after=after,
            unavailable=args.unavailable,
            proposed=args.proposed,
        )
        _write_network_json(step)
        return int(step["matches"] is False)
    if args.action == "verify-trace":
        checked = verify_trace(
            decode(_read(args.file)), before=before, after=after, unavailable=args.unavailable
        )
        _write_network_json(
            {
                "verified": True,
                "before": checked["before"]["fingerprint"],
                "after": checked["after"]["fingerprint"],
                "review": checked["review"],
            }
        )
        return 0
    report = trace_network(before, after, unavailable=args.unavailable)
    if args.format == "html":
        from .network_report import render_trace

        print(render_trace(report), end="")
    else:
        _write_network_json(report)
    return int(args.fail_on_review and bool(report["review"]))


def run(args):
    action = args.action
    if action in ("pin-build", "review-build", "explain-build", "answer-build"):
        from .build_review_cli import run as build_review_run

        return build_review_run(args, _read_bytes)
    if action == "journal":
        from .journal_cli import run as journal_run

        return journal_run(args, _read_bytes)
    if action == "issue-checkpoint":
        _write_network_json(
            issue_checkpoint(
                _read(args.file),
                args.node,
                scope=args.scope,
                unavailable=args.unavailable,
                epoch=args.epoch,
            )
        )
        return 0
    if action == "exchange":
        from .exchange_cli import run as exchange_run

        return exchange_run(args, _read_bytes)
    if action == "outbox":
        from .outbox_cli import run as outbox_run

        return outbox_run(args, _read_bytes)
    if action == "delivery":
        from .delivery_cli import run as delivery_run

        return delivery_run(args, _read_bytes)
    if action == "table-diff":
        from .decision_table import MAX_TABLE, compare_tables, prepare_table

        def approved(path, approval):
            if path == "-" or approval == "-":
                raise WireError("use separate table and approval files")
            binding = decode(_read_bytes(approval, 16384))
            return prepare_table(_read_bytes(path, MAX_TABLE), binding)

        report = compare_tables(
            approved(args.before, args.before_approval), approved(args.after, args.after_approval)
        )
        print(canonical(report))
        return 0
    if action == "observer":
        from .observer_cli import run as observer_run

        return observer_run(args, _read_bytes)
    if action in ("turns", "tracked"):
        from .turns_cli import run as turns_run

        return turns_run(args, _read_bytes)
    if action == "scope":
        from .scope_cli import run as scope_run

        return scope_run(args, _read_bytes)
    if action == "challenge":
        from .challenge_cli import run as challenge_run

        return challenge_run(args, _read_bytes)
    if action == "trial":
        from .trial_cli import run as trial_run

        return trial_run(args, _read_bytes)
    if action == "pilot":
        from .pilot_cli import run as pilot_run

        return pilot_run(args, _read_bytes)
    if action == "archive":
        return _archive_run(args)
    if action == "inbox":
        return _inbox_run(args)
    if action in ("reply", "verify-reply"):
        return _reply_run(args)
    if action in ("network", "trace", "why-network", "verify-trace", "mcp-trace", "followup"):
        return _network_run(args)
    if action in ("from-github", "capture-github"):
        from .github import capture_run, from_run

        exported = decode(_read(args.file))
        if action == "from-github":
            print(from_run(exported, args.sha, args.require), end="")
        else:
            print(canonical(capture_run(exported, args.sha, args.require)))
        return 0
    if action == "compare-github":
        from .github import compare_runs

        if (args.before, args.after, args.receipt).count("-") > 1:
            raise WireError("at most one comparison input can use stdin")
        old = decode(_read(args.before))
        new = decode(_read(args.after))
        saved = None
        if args.receipt is not None:
            saved = decode(_read(args.receipt))
            if not isinstance(saved, dict):
                raise WireError("expected a checks.pass receipt")
        report = compare_runs(old, new, earlier_receipt=saved)
        if args.format == "html":
            from .run_report import render_report

            print(render_report(report), end="")
        else:
            print(canonical(report))
        return int(args.fail_on_stale and not report["receipt_current"])
    if action == "verify-github":
        from .github import verify_change

        checked = verify_change(decode(_read(args.file)), before=args.before, after=args.after)
        print(
            canonical(
                {
                    "verified": True,
                    "before": args.before,
                    "after": args.after,
                    "status": checked["after"]["status"],
                    "receipt_current": checked["receipt_current"],
                }
            )
        )
        return 0
    if action in ("visibility", "verify-visibility"):
        files = (args.before, args.after, args.boundaries, getattr(args, "report", None))
        if files.count("-") > 1:
            raise WireError("only one visibility input can use stdin")
        before = parse(_read(args.before))
        after = parse(_read(args.after))
        boundaries = decode(_read_bytes(args.boundaries))
        if action == "verify-visibility":
            report = decode(_read_bytes(args.report))
            checked = verify_visibility(before, after, args.goal, report, boundaries=boundaries)
        else:
            checked = trace_visibility(before, after, args.goal, boundaries=boundaries)
        print(canonical(checked))
        return 0
    if action in ("changes", "verify-changes"):
        files = (args.before, args.after, args.order, getattr(args, "report", None))
        if files.count("-") > 1:
            raise WireError("only one change input can use stdin")
        before = parse(_read(args.before))
        after = parse(_read(args.after))
        order = None
        if args.order is not None:
            order = decode(_read_bytes(args.order, MAX_PACKET))
            if not isinstance(order, list):
                raise WireError("expected a JSON list of new event ids")
        if action == "verify-changes":
            report = decode(_read_bytes(args.report, MAX_PACKET))
            checked = verify_changes(before, after, args.goal, report, order=order)
        else:
            checked = trace_changes(before, after, args.goal, order=order)
        print(canonical(checked))
        return 0
    if action == "transition":
        if args.before == args.after == "-":
            raise WireError("only one snapshot can use stdin")
        print(
            canonical(
                explain_transition(parse(_read(args.before)), parse(_read(args.after)), args.goal)
            )
        )
        return 0
    if action == "example":
        if args.proposal:
            if args.name != "visit":
                raise WireError("use example visit --proposal for the bundled proposal")
            print(sample("visit", ".json"), end="")
        else:
            print(sample(args.name), end="")
        return 0
    if action == "studio":
        from .studio import serve

        serve(args.port, launch=args.open)
        return 0
    if action == "mcp":
        from .mcp import serve

        if "-" in (args.file, args.proposal, args.decisions):
            raise WireError("MCP reserves standard input, specify a file")
        proposal, decisions = _review_files(args)
        serve(_read(args.file), proposal=proposal, decisions=decisions)
        return 0
    policy, events = parse(_read(args.file))
    step = getattr(args, "step", None)
    if step is not None:
        if not 0 <= step <= len(events):
            raise WireError(f"step must be between 0 and {len(events)}")
        events = events[:step]
    if action == "check":
        result = {"session": policy.name, "digest": digest(policy, events), "events": len(events)}
    elif action == "impact":
        result = impact(policy, events, args.goal)
    elif action == "investigate":
        result = investigate(policy, events, args.goal, unavailable=args.unavailable)
    elif action == "review":
        proposal, decisions = _review_files(args)
        result = review(policy, events, proposal, decisions=decisions)
    elif action == "ask":
        result = evaluate(policy, events, args.goal)
    elif action == "receipt":
        result = receipt(policy, events, args.goal)
    elif action == "verify":
        result = verify(policy, events, args.goal, decode(_read(args.receipt_file, MAX_PACKET)))
    elif action == "cursor":
        result = cursor(policy, events)
    elif action == "send":
        base = decode(_read(args.since, MAX_PACKET)) if args.since else {}
        if not isinstance(base, dict):
            raise WireError("invalid cursor")
        if args.binary:
            if sys.stdout.isatty():
                raise WireError("redirect binary output to a file or pipe")
            sys.stdout.buffer.write(pack(policy, events, base))
            return 0
        result = packet(policy, events, base)
    elif action == "merge":
        merged = load_packet(
            policy, events, _read_bytes(args.packet_file, MAX_PACKET), writers=args.writer
        )
        doc = render(policy, merged)
        if len(doc.encode()) > MAX_BYTES:
            raise WireError("merged source exceeds 8 MiB, use a smaller session")
        print(doc, end="")
        return 0
    print(canonical(result))
    return int(action == "verify" and not result["current"])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        if argv and argv[0] in ("pin-build", "review-build", "explain-build", "answer-build"):
            from .build_review_cli import parse_args

            args = parse_args(_parser(), argv)
        else:
            args = _parser().parse_args(argv)
        return run(args)
    except (OSError, UnicodeError, WireError) as exc:
        print(f"premisewire: {exc}", file=sys.stderr)
        return 2
