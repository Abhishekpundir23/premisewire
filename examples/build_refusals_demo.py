"""Show only verified guidance for a blocked proposal in a synthetic SQLite review."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    WireError,
    build_action_menu_journals,
    canonical,
    explain_build_refusal_journals,
    verify_build_refusal_journals,
)
from premisewire.protocol import decode

from .build_reopen_demo import SCENARIOS, create


def review(directory, *, proposal="A", rotation=0, stale=False):
    def packet(name):
        return (directory / f"{name}.json").read_bytes()

    def authority():
        return decode(packet("authority"))

    polls = [decode(packet("start")), decode(packet("final"))]
    inputs = (
        packet("answer"),
        packet("plan"),
        packet("previous"),
        packet("explanation"),
        polls,
        polls,
    )
    checks = dict(
        expected=decode(packet("context")),
        bookmark=decode(packet("bookmark")),
        rotation=rotation,
    )
    live = directory / "journal.sqlite", directory / "next-journal.sqlite", *inputs
    if stale:
        # Only the displayed menu uses the historical approvals and records.
        menu = build_action_menu_journals(
            directory / "left.sqlite",
            directory / "right.sqlite",
            *inputs,
            authority=lambda: decode(packet("saved-authority")),
            **checks,
        )
    else:
        menu = build_action_menu_journals(*live, authority=authority, **checks)

    data = canonical(menu).encode()
    report = explain_build_refusal_journals(data, proposal, *live, authority=authority, **checks)
    # Verify against current inputs again before showing any explanation.
    return verify_build_refusal_journals(
        canonical(report).encode(), data, proposal, *live, authority=authority, **checks
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=SCENARIOS, default="corrected")
    parser.add_argument("--proposal", default="A", help="letter submitted by the reviewer")
    parser.add_argument("--rotation", type=int, choices=range(6), default=0)
    parser.add_argument("--stale", action="store_true", help="use the menu shown at acceptance")
    args = parser.parse_args(argv)

    with TemporaryDirectory() as root:
        directory = Path(root) / "review"
        create(directory, args.scenario)
        try:
            guidance = review(
                directory, proposal=args.proposal, rotation=args.rotation, stale=args.stale
            )
        except WireError:
            print("No verified refusal to display.", file=sys.stderr)
            return 2

    print(guidance)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
