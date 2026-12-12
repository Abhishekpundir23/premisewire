"""Command line. JSON on stdout, diagnostics on stderr, no in-place document edits."""

import argparse
import sys
from pathlib import Path

from . import (
    WireError,
    __version__,
    canonical,
    cursor,
    digest,
    evaluate,
    impact,
    investigate,
    load_packet,
    pack,
    packet,
    parse,
    render,
    review,
)
from .protocol import MAX_BYTES, MAX_PACKET, decode
from .receipt import receipt, verify
from .studio import SAMPLES, sample


def _read_bytes(path, limit=MAX_BYTES):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 1)
    else:
        with Path(path).open("rb") as stream:
            data = stream.read(limit + 1)
    if len(data) > limit:
        raise WireError(f"input exceeds {limit} bytes")
    return data


def _read(path, limit=MAX_BYTES):
    return _read_bytes(path, limit).decode("utf-8")


def _parser():
    parser = argparse.ArgumentParser(
        prog="premisewire", description="Share, query and replay agent evidence"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)
    ingest = commands.add_parser(
        "from-github", help="convert one gh run view JSON export to a new document"
    )
    ingest.add_argument("file", help="JSON path or - for stdin")
    ingest.add_argument("--sha", required=True, help="expected commit SHA")
    ingest.add_argument(
        "--require",
        action="append",
        required=True,
        help="exact job name, repeat for each required job",
    )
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


def run(args):
    action = args.action
    if action == "from-github":
        from .github import from_run

        print(from_run(decode(_read(args.file)), args.sha, args.require), end="")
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
    args = _parser().parse_args(argv)
    try:
        return run(args)
    except (OSError, UnicodeError, WireError) as exc:
        print(f"premisewire: {exc}", file=sys.stderr)
        return 2
