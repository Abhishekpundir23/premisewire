"""Keep the ferry reports where they are when the desk opens the rest."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.report_menu_demo import Desk, wire

LABELS = (
    "Harbor Ferry East Departures",
    "Airport Shuttle",
    "Harbor Ferry West Departures",
    "Baggage Desk",
    "Harbor Ferry Island Departures",
    "Shuttle Delays",
    "Staff Notes",
)
QUESTION = "Can I see the harbor ferry departures?"


def reply(automatic):
    if automatic is not None:
        print(f"Example user chose {automatic}.")
        return automatic
    try:
        return input("Your choice > ").strip()
    except EOFError:
        return "0"


def selection(key, names):
    if key == "0":
        return None
    for slot, name in enumerate(names, 1):
        if key == str(slot):
            return slot, name
    raise pw.WireError("Invalid selection.")


def change(desk, scenario):
    if scenario == "revoked":
        desk.visible.remove(1)
    elif scenario == "renewed":
        desk.grants[1]["generation"] += 1
    elif scenario == "corrected":
        desk.source.record("audit", "assert", "!" + desk.goals[1], "Check the airport service.")


def review(desk, options):
    turn = token_hex(16)
    args = QUESTION, turn
    view = pw.report_focus(*args, **desk.capture())
    saved = wire(view)

    def full(row):
        return " ".join(filter(None, (view["prefix"], row, view["suffix"])))

    names = [full(row) for row in view["rows"]]
    print(QUESTION)
    print("Choose a report")
    if view["prefix"] or view["suffix"]:
        print(full("…"))
    for slot, row in enumerate(view["rows"], 1):
        print(f"{slot}. {row}")
    if view["more"]:
        print("a. Show all reports")
    print("0. None of these")
    key = reply(None if options.interactive else "a")
    if options.before:
        change(desk, options.scenario)

    if key == "a" and view["more"]:
        more = pw.append_reports(saved, *args, **desk.capture())
        extra = wire(more)
        print("Other reports")
        for slot, row in enumerate(more["labels"], len(names) + 1):
            print(f"{slot}. {row}")
        names.extend(more["labels"])
        key = reply(None if options.interactive else "2")
        picked = selection(key, names)
        if not options.before:
            change(desk, options.scenario)
        answer = pw.answer_append(saved, extra, picked, *args, **desk.capture())
    else:
        picked = selection(key, names)
        if not options.before:
            change(desk, options.scenario)
        answer = pw.answer_focus(saved, picked[1] if picked else None, *args, **desk.capture())
    if answer is None:
        print("No report selected.")
    else:
        print(f"{answer['label']} is {answer['status']}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument(
        "--scenario", choices=("steady", "revoked", "renewed", "corrected"), default="steady"
    )
    parser.add_argument("--before", action="store_true", help="Change access before showing more.")
    options = parser.parse_args(argv)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        try:
            return review(Desk(Path(tmp), stack, LABELS), options)
        except pw.WireError:
            print("No answer shown. Start again with a fresh menu.", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
