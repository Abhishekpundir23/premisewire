"""Read-only transfer comparison for two independently pinned SQLite snapshots."""

import argparse
import sys

from premisewire import Journal, JournalStore, WireError, canonical, parse
from premisewire.challenge_cli import _Once
from premisewire.cli import _read

from . import estimate, receive, send


def compare(opening, closing, local):
    """Return byte counts only, after checking both paths and an identical retry."""
    request, minimum = estimate(opening, local)
    frame, suffix = send(opening, closing, request)
    inline = closing.update(opening.pin)
    saved = receive(opening, local, frame, suffix, closing.pin)
    again = receive(saved, local, frame, suffix, closing.pin)
    baseline = opening.apply(inline, target=closing.pin)
    response = len(frame) + len(suffix)
    first = len(request) + response
    if saved.update() != baseline.update() or again is not saved or len(inline) - first < minimum:
        raise WireError("comparison disagrees with the verified history")
    return dict(
        inventory=len(request),
        publications=len(frame),
        missing_evidence=len(suffix),
        minimum_saving=minimum,
        would_request=minimum > 0,
        first=dict(inline=len(inline), partial=first),
        with_retry=dict(inline=2 * len(inline), partial=first + response),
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
    args = parser.parse_args(argv)
    try:
        policy, _ = parse(_read(args.source))
        other, path = args.cache_store
        closing = JournalStore(args.store, policy, args.receiver, read_only=True).read()
        local = JournalStore(path, policy, other, read_only=True).read()
        if (closing.pin, local.pin) != (args.target, args.cache_target):
            raise WireError("saved histories differ from the trusted pins")
        cuts = closing.boundaries[: closing._position(args.since)]
        count = sum(len(c["events"]) for c in cuts)
        opening = Journal(policy, args.receiver, closing.events[:count], boundaries=cuts)
        result = compare(opening, closing, local)
    except (WireError, OSError, UnicodeError) as exc:
        print(f"Cannot compare transfers. {exc}", file=sys.stderr)
        return 1
    print(canonical(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
