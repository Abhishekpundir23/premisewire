"""Ask QA which map export to review, without changing any records."""

import argparse
import sys

from premisewire import (
    Journal,
    WireError,
    answer_correction_choices,
    canonical,
    correction_choices,
    parse,
    verify_correction_choice,
    verify_correction_choices,
)

THREAD = """wire 1 atlas
source qa east.midnight west.midnight east.dawn labels.synced tides.loaded
source ops maps.published

qa:1 + east.midnight "East midnight map export passed."
qa:2 + east.dawn "East dawn map export passed."
ops:1 + maps.published "Midnight map export published."
qa:3 - qa:1 "That was the preview log."
qa:4 + !east.midnight "East midnight map export failed."
qa:5 + west.midnight "West midnight map export passed."
qa:6 + labels.synced "Midnight label sync finished."
qa:7 + tides.loaded "Morning tide data loaded."
"""
WITHDRAWAL = 'qa:8 - qa:5 "The West log came from a test run."'
REQUEST = "Please correct my midnight map export result."


def journal(*, withdrawn=False):
    policy, events = parse(THREAD + (WITHDRAWAL if withdrawn else ""))
    boundaries = [dict(kind="commit", events=[event.id]) for event in events]
    return Journal(policy, "desk", events, boundaries=boundaries)


def display(current, view, latest):
    access = dict(writer="qa", view=view, latest=latest)
    menu = canonical(correction_choices(current, REQUEST, **access)).encode()
    checked = verify_correction_choices(menu, current, REQUEST, **access)
    events = {event.id: event for event in current.events}
    if view == "short":
        print(f'QA says, "{REQUEST}"')
        print("Which result did you mean?")
    else:
        print("All active QA reports, oldest first")
    for key in checked["choices"]:
        event = events[key]
        print(key, event.value, event.evidence)
    if checked["more"]:
        print("Show all")
    print("None of these", flush=True)
    return menu


def review(answers, scenario):
    current = journal()
    generation = 1

    def latest():
        # A real host would read the live display grant on every call.
        return dict(pin=current.pin, writer="qa", generation=generation, scope="correction-choices")

    view = "short"
    menu = display(current, view, latest)
    for step, selection in enumerate(answers, start=1):
        if step == len(answers):
            if scenario == "withdrawn":
                current = journal(withdrawn=True)
                print("QA withdrew the West report before answering.")
            elif scenario == "renewed":
                generation += 1
                print("The host renewed display permission before QA answered.")

        args = menu, current, REQUEST, selection
        access = dict(writer="qa", view=view, latest=latest)
        reply = canonical(answer_correction_choices(*args, **access)).encode()
        choice = verify_correction_choice(reply, *args, **access)["selection"]
        if choice == "all":
            view = "all"
            menu = display(current, view, latest)
        elif choice is None:
            print('Reviewer asks, "Which run should we look at?"')
        else:
            print(f"QA selected {choice} for review.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--show-all", action="store_true", help="open the full list first")
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--select", metavar="ID", help="choose a displayed ID, e.g. qa:4")
    answer.add_argument("--none", action="store_true", help='choose "None of these"')
    parser.add_argument(
        "--scenario",
        choices=("current", "withdrawn", "renewed"),
        default="current",
        help="simulate a change before the last answer",
    )
    args = parser.parse_args(argv)
    answers = ["all"] if args.show_all else []
    if args.select == "all":
        parser.error("Use --show-all to open the full list.")
    if args.none or args.select is not None:
        answers.append(args.select)
    if not answers and args.scenario != "current":
        parser.error("Choose --show-all, --select ID or --none to simulate a stale answer.")

    try:
        review(answers, args.scenario)
    except WireError:
        sys.stdout.flush()
        print("Could not verify this choice. No records changed.", file=sys.stderr)
        return 2
    print("No records changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
