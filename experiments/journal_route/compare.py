"""Compare two pinned journals offline. Project transfer time without CPU or acknowledgments."""

import argparse
import gzip
import sys

from premisewire import Journal, JournalStore, WireError, canonical, parse
from premisewire.challenge_cli import _Once
from premisewire.cli import _read

from .select import choose


def _message(raw):
    """Use gzip only when the entire individual message becomes smaller."""
    size = len(raw)
    compressed = len(gzip.compress(raw, compresslevel=6, mtime=0)) if raw else 0
    return dict(raw=size, sent=min(size, compressed), gzip=compressed < size)


def compare(opening, closing, local, *, mbps, delay_us):
    """Choose before inspecting the sender. Then verify both paths and one lost reply.

    The host must independently verify the supplied journals. Pass None for an
    unavailable second journal. A conflicting second journal fails the comparison
    even if the selector would have sent the inline message.
    """
    decision = choose(opening, local, mbps=mbps, delay_us=delay_us)
    if type(closing) is not Journal:
        raise WireError("expected a checked closing journal")
    target = closing.pin
    inline = closing.update(opening.pin)
    saved = opening.apply(inline, target=target)
    if saved.apply(inline, target=target) is not saved or saved.update() != closing.update():
        raise WireError("inline replay differs from the pinned history")
    messages = dict(inline=_message(inline))
    if local is not None:
        request = opening.inventory(local)
        if decision.route == "partial" and decision.request != request:
            raise WireError("selected inventory changed")
        frame, suffix = closing.supply(opening, request)
        parts = dict(local=local, suffix=suffix, target=target)
        result = opening.apply_partial(frame, **parts)
        retry = result.apply_partial(frame, **parts)
        if retry is not result or result.update() != saved.update():
            raise WireError("partial replay differs from inline delivery")
        messages.update(inventory=_message(request), frame=_message(frame), suffix=_message(suffix))

    def cost(size, extra_us=0):
        # One decimal Mbit/s carries one bit per microsecond. Round up once.
        return dict(bytes=size, projected_ns=(8000 * size + mbps - 1) // mbps + 1000 * extra_us)

    def totals(copies):
        direct = cost(copies * messages["inline"]["sent"])
        partial = None
        regret = 0
        if local is not None:
            # Only the response is repeated after a lost acknowledgment.
            reply = messages["frame"]["sent"] + messages["suffix"]["sent"]
            partial = cost(messages["inventory"]["sent"] + copies * reply, delay_us)
            difference = partial["projected_ns"] - direct["projected_ns"]
            regret = max(0, difference if decision.route == "partial" else -difference)
        return dict(inline=direct, partial=partial, regret_ns=regret)

    return dict(
        route=decision.route,
        mbps=mbps,
        delay_us=delay_us,
        estimate_bytes=dict(
            credit=decision.credit, overhead=decision.overhead, delay=decision.delay
        ),
        messages=messages,
        first=totals(1),
        with_retry=totals(2),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", help="policy declarations in a .pw file")
    parser.add_argument("receiver", help="reviewer's receiver name")
    parser.add_argument("store", help="reviewer's closing SQLite store")
    parser.add_argument(
        "--cache-store", required=True, nargs=2, metavar=("RECEIVER", "DATABASE"), action=_Once
    )
    parser.add_argument("--target", required=True, action=_Once, help="trusted reviewer pin")
    parser.add_argument("--cache-target", required=True, action=_Once, help="trusted cache pin")
    parser.add_argument("--since", action=_Once, help="earlier reviewer pin (default empty)")
    parser.add_argument(
        "--mbps",
        type=int,
        required=True,
        action=_Once,
        help="symmetric link rate in Mbit/s (1–10000)",
    )
    parser.add_argument(
        "--delay-us",
        type=int,
        required=True,
        action=_Once,
        help="extra inventory round trip in microseconds (0–10000000, zero for a shared request)",
    )
    args = parser.parse_args(argv)
    # Keep local evidence and identifiers out of diagnostics.
    stage = "reading the policy"
    try:
        policy, _ = parse(_read(args.source))
        other, path = args.cache_store
        stage = "checking the reviewer store"
        closing = JournalStore(args.store, policy, args.receiver, read_only=True).read()
        stage = "checking the cache store"
        local = JournalStore(path, policy, other, read_only=True).read()
        stage = "matching both trusted pins"
        if (closing.pin, local.pin) != (args.target, args.cache_target):
            raise WireError("saved histories differ from the trusted pins")
        stage = "checking the opening pin"
        cuts = closing.boundaries[: closing._position(args.since)]
        count = sum(len(c["events"]) for c in cuts)
        opening = Journal(policy, args.receiver, closing.events[:count], boundaries=cuts)
        stage = "verifying the link settings and both deliveries"
        result = compare(opening, closing, local, mbps=args.mbps, delay_us=args.delay_us)
    except (WireError, OSError, UnicodeError):
        print(f"Comparison failed while {stage}.", file=sys.stderr)
        return 1
    print(canonical(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
