"""Check a proposed review step against two synthetic SQLite journals."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    WireError,
    build_action_menu_journals,
    canonical,
    check_build_action_journals,
    recommend_build_action_journals,
)
from premisewire.protocol import decode

from .build_reopen_demo import SCENARIOS, create

_HOST = object()


def review(directory, *, proposal=_HOST, rotation=0, stale=False):
    def packet(name):
        return (directory / f"{name}.json").read_bytes()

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

    def authority():
        # Read both approvals afresh on every sample.
        return decode(packet("authority"))

    if stale:
        # Simulate a person choosing from the menu that was open at acceptance.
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
    # This demo selects the host script only when the CLI option is absent.
    if proposal is _HOST:
        decision = recommend_build_action_journals(data, *live, authority=authority, **checks)
    else:
        decision = check_build_action_journals(data, proposal, *live, authority=authority, **checks)
    return menu, decision


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=SCENARIOS, default="corrected")
    parser.add_argument(
        "--proposal", default=_HOST, help="one letter A through F, omit for the host script"
    )
    parser.add_argument("--rotation", type=int, choices=range(6), default=0)
    parser.add_argument(
        "--stale", action="store_true", help="submit the original menu for checking"
    )
    args = parser.parse_args()

    with TemporaryDirectory() as root:
        directory = Path(root) / "review"
        create(directory, args.scenario)
        try:
            menu, decision = review(
                directory, proposal=args.proposal, rotation=args.rotation, stale=args.stale
            )
        except WireError:
            print("Blocked. The menu or proposal failed the live check.", file=sys.stderr)
            return 2

    facts = menu["facts"]
    print(
        "  ".join(f"{key} {action}" for key, action in zip("ABCDEF", menu["options"], strict=True))
    )
    print(f"Review status is {facts['status']}.")
    if facts["evidence"] is not None:
        print(f"The save history comparison is {facts['evidence']}.")
    print(f"Checked advice is {decision['action']}. No action was taken.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
