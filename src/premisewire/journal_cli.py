"""Command-line exchange between a publisher and a persistent reviewer."""

import sys

from .challenge_cli import _Once
from .journal import Journal
from .journal_store import JournalStore
from .model import WireError
from .protocol import canonical, decode, parse, policy_id
from .watch import Watch


def commands(parsers):
    parser = parsers.add_parser("journal", help="verify a receiver's publication history")
    actions = parser.add_subparsers(dest="operation", required=True)
    for name, help_text in (
        ("pin", "derive a trusted pin from the receiver's own history"),
        ("send", "encode publications as a binary update"),
        ("apply", "advance the reviewer's SQLite journal atomically"),
        ("watch", "recover changes to several saved questions from SQLite"),
        ("show", "read a verified decision history from SQLite"),
        ("brief", "write a checkable decision brief from SQLite"),
        ("verify-brief", "verify an exact brief against a pinned SQLite history"),
    ):
        cmd = actions.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("receiver", help="trusted receiver name")
        if name in ("pin", "send"):
            cmd.add_argument("source", help="full .pw history")
            cmd.add_argument("boundaries", help="JSON receiver groups starting at empty")
        else:
            cmd.add_argument("source", help=".pw source for its policy declarations only")
            cmd.add_argument("store", help="reviewer's journal database")
            cmd.add_argument("--target", required=True, action=_Once, help="trusted journal pin")
        if name in ("show", "send", "watch"):
            cmd.add_argument("--since", action=_Once, help="previous journal pin (default empty)")
        if name in ("brief", "verify-brief"):
            cmd.add_argument("--since", required=True, action=_Once, help="trusted opening pin")
            cmd.add_argument("goal", help="expected unsigned goal")
        if name == "verify-brief":
            cmd.add_argument("packet", help="exact decision brief or - for stdin")
            cmd.add_argument(
                "--text", action=_Once, nargs=0, help="display the checked summary as plain text"
            )
        if name == "send":
            cmd.add_argument("--cached", action="store_true", help="send only grouping information")
        if name == "apply":
            cmd.add_argument("update", help="binary update or - for stdin")
            caches = cmd.add_mutually_exclusive_group()
            caches.add_argument("--cache", action=_Once, help="exact closing .pw history for PWC1")
            caches.add_argument(
                "--cache-store",
                action=_Once,
                nargs=2,
                metavar=("RECEIVER", "DATABASE"),
                help="read exact closing events from another SQLite journal for PWC1",
            )
        if name == "watch":
            cmd.add_argument(
                "--strategy",
                action=_Once,
                choices=("auto", "incremental", "batch"),
                help="evaluation method (default auto)",
            )
            cmd.add_argument("goals", nargs="+", help="distinct unsigned atoms to track")
        if name == "show":
            cmd.add_argument("goal", help="unsigned atom to replay")

    for name, help_text in (
        ("compare", "compare two pinned SQLite journals for one goal"),
        ("verify-comparison", "check an exact comparison against both saved histories"),
        ("analyze-gaps", "test whether missing save boundaries can change a comparison"),
        ("verify-gaps", "check an exact gap analysis against both saved histories"),
    ):
        cmd = actions.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("left_receiver", help="trusted left receiver name")
        cmd.add_argument("source", help=".pw source for the shared policy or - for stdin")
        cmd.add_argument("left_store", help="left journal database")
        cmd.add_argument("right_receiver", help="trusted right receiver name")
        cmd.add_argument("right_store", help="right journal database")
        cmd.add_argument("goal", help="expected unsigned goal")
        if name in ("verify-comparison", "verify-gaps"):
            kind = "comparison" if name == "verify-comparison" else "gap analysis"
            cmd.add_argument("packet", help=f"exact {kind} bytes or - for stdin")
        for side in ("left", "right"):
            cmd.add_argument(
                f"--{side}-target", required=True, action=_Once, help=f"trusted {side} journal pin"
            )
        cmd.add_argument(
            "--text", action=_Once, nargs=0, help="display the checked report as plain text"
        )


def _comparison(args, read):
    if args.operation in ("analyze-gaps", "verify-gaps"):
        from .journal_gaps import (
            MAX_GAP_ANALYSIS,
            analyze_gaps,
            render_gap_analysis,
            verify_gap_analysis,
        )

        kind, limit = "gap analysis", MAX_GAP_ANALYSIS
        build, verify, render = analyze_gaps, verify_gap_analysis, render_gap_analysis
    else:
        from .journal_comparison import (
            MAX_COMPARISON,
            compare_journals,
            render_comparison,
            verify_comparison,
        )

        kind, limit = "journal comparison", MAX_COMPARISON
        build, verify, render = compare_journals, verify_comparison, render_comparison

    if "-" in (args.left_store, args.right_store):
        raise WireError("expected two journal database paths")
    stage = "reading the shared policy"
    try:
        policy, _ = parse(read(args.source).decode("utf-8"))
        # Receive the entire request before taking either independent snapshot.
        stage = f"reading the {kind}"
        packet = read(args.packet, limit) if args.operation.startswith("verify-") else None
        stage = "reading the left journal"
        left = JournalStore(args.left_store, policy, args.left_receiver, read_only=True).read()
        stage = "reading the right journal"
        right = JournalStore(args.right_store, policy, args.right_receiver, read_only=True).read()
        pins = dict(left_target=args.left_target, right_target=args.right_target)
        stage = f"checking the {kind}"
        if packet is None:
            packet = canonical(build(left, right, args.goal, **pins)).encode("utf-8")
        elif args.text is None:
            # Verification requires byte equality, so this packet can be piped again.
            verify(packet, left, right, args.goal, **pins)
        if args.text is not None:
            report = render(packet, left, right, args.goal, **pins)
            packet = report.encode("utf-8") + b"\n"
    except (OSError, RuntimeError, UnicodeError, WireError):
        # Path.resolve can raise RuntimeError with a private path on Python 3.11–3.12.
        raise WireError(f"failed while {stage}") from None
    sys.stdout.buffer.write(packet)
    return 0


def _brief(args, read):
    from .journal_brief import MAX_BRIEF, decision_brief, render_brief, verify_brief

    if args.store == "-":
        raise WireError("expected a journal database path")
    stage = "reading the policy"
    try:
        policy, _ = parse(read(args.source).decode("utf-8"))
        # Finish receiving a potentially slow pipe before taking the local snapshot.
        stage = "reading the decision brief"
        packet = read(args.packet, MAX_BRIEF) if args.operation == "verify-brief" else None
        stage = "reading the saved journal"
        saved = JournalStore(args.store, policy, args.receiver, read_only=True).read()
        pins = dict(since=args.since, target=args.target)
        if args.operation == "brief":
            stage = "building the decision brief"
            output = decision_brief(saved, args.goal, **pins)
        else:
            stage = "checking the decision brief"
            if args.text is not None:
                report = render_brief(packet, saved, args.goal, **pins)
            else:
                report = canonical(verify_brief(packet, saved, args.goal, **pins))
            output = report.encode("utf-8") + b"\n"
    except (OSError, UnicodeError, WireError):
        # Invalid records, paths and packet bytes stay out of the diagnostic.
        raise WireError(f"failed while {stage}") from None
    sys.stdout.buffer.write(output)
    return 0


def run(args, read):
    inputs = [
        getattr(args, name, None) for name in ("source", "boundaries", "update", "cache", "packet")
    ]
    if inputs.count("-") > 1:
        raise WireError("only one journal input can use stdin")
    if args.operation in ("compare", "verify-comparison", "analyze-gaps", "verify-gaps"):
        return _comparison(args, read)
    if args.operation in ("brief", "verify-brief"):
        return _brief(args, read)
    policy, events = parse(read(args.source).decode("utf-8"))
    if args.operation in ("pin", "send"):
        groups = decode(read(args.boundaries))
        if not isinstance(groups, list):
            raise WireError("expected a list of receiver groups")
        history = Journal(policy, args.receiver, events, boundaries=groups)
        if args.operation == "pin":
            print(history.pin)
        else:
            if sys.stdout.isatty():
                raise WireError("redirect binary output to a file or pipe")
            sys.stdout.buffer.write(history.update(args.since, cached=args.cached))
        return 0

    if args.store == "-":
        raise WireError("expected a journal database path")
    if args.operation in ("show", "watch"):
        saved = JournalStore(args.store, policy, args.receiver, read_only=True).read()
        if saved.pin != args.target:
            raise WireError("saved journal does not match the expected target")
        if args.operation == "watch":
            _, report = Watch.replay(
                saved,
                args.goals,
                target=args.target,
                since=args.since,
                strategy=args.strategy or "auto",
            )
        else:
            report = saved.visibility(args.goal, since=args.since)
        print(canonical(report))
        return 0

    cache = None
    if args.cache is not None:
        other, cache = parse(read(args.cache).decode("utf-8"))
        if policy_id(other) != policy_id(policy):
            raise WireError("different cache policy")
    elif args.cache_store is not None:
        receiver, database = args.cache_store
        if database == "-":
            raise WireError("expected a cache journal database path")
        # Read a single consistent snapshot before opening the destination.
        # Its save order is irrelevant. The target belongs to the destination.
        cache = JournalStore(database, policy, receiver, read_only=True).read()
    data = read(args.update)
    store = JournalStore(args.store, policy, args.receiver)
    checked = store.apply(data, target=args.target, cache=cache)
    print(
        canonical(
            dict(
                pin=checked.pin,
                receiver=checked.receiver,
                snapshot=checked.snapshot,
                events=len(checked.events),
                groups=len(checked.boundaries),
            )
        )
    )
    return 0
