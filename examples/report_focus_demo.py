"""Choose a route, inspect every report, or decline before a live recheck."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.report_menu_demo import Desk, wire

LABELS = (
    "Morning Route North Stops",
    "Morning Route South Stops",
    "Morning Route West Stops",
    "Evening Dispatch",
    "Late Parcels",
    "Returned Parcels",
    "Vehicle Inspections",
)
QUESTION = "Which morning route shows the stops in the south?"


def choose(names, rows, heading, more, automatic):
    print("Choose a report")
    if heading:
        print(heading)
    for i, row in enumerate(rows, 1):
        print(f"{i}. {row}")
    if more:
        print("a. Show all reports")
    print("0. None of these")
    if automatic is None:
        try:
            key = input("Your choice > ").strip()
        except EOFError:
            key = "0"
    else:
        key = automatic
        print(f"Example user chose {key}.")
    if key == "a" and more:
        return True, None
    options = {str(i): name for i, name in enumerate(names, 1)}
    if key == "0":
        return False, None
    if key not in options:
        raise pw.WireError("No valid choice.")
    return False, options[key]


def review(desk, scenario, interactive, show_all):
    turn = token_hex(16)
    print(QUESTION)
    short = pw.report_focus(QUESTION, turn, **desk.capture())
    saved = wire(short)
    prefix, suffix = short["prefix"], short["suffix"]

    def fill(row):
        return " ".join(filter(None, (prefix, row, suffix)))

    names = [fill(row) for row in short["rows"]]
    more, name = choose(
        names,
        short["rows"],
        fill("…") if prefix or suffix else "",
        short["more"],
        None if interactive else ("a" if show_all else "2"),
    )
    if scenario == "revoked":
        desk.visible.remove(1)
    elif scenario == "renewed":
        desk.grants[1]["generation"] += 1
    elif scenario == "corrected":
        desk.source.record("audit", "assert", "!" + desk.goals[1], "Delivery disputed.")

    if more:
        menu = pw.expand_report(saved, QUESTION, turn, **desk.capture())
        full = wire(menu)
        _, name = choose(menu["labels"], menu["labels"], "", False, None if interactive else "5")
        result = pw.answer_report(full, name, QUESTION, turn, **desk.capture())
    else:
        result = pw.answer_focus(saved, name, QUESTION, turn, **desk.capture())
    if result is None:
        print("No report selected.")
    else:
        print(
            f"{result['label']} is {result['status']} "
            f"({result['support']} for, {result['opposition']} against)."
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interactive", action="store_true")
    mode.add_argument("--show-all", action="store_true")
    parser.add_argument(
        "--scenario", choices=("steady", "revoked", "renewed", "corrected"), default="steady"
    )
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder, ExitStack() as stack:
        try:
            return review(
                Desk(Path(folder), stack, LABELS), args.scenario, args.interactive, args.show_all
            )
        except pw.WireError:
            print("No answer shown. Start again with a fresh menu.", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
