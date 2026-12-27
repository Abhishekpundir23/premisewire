"""Follow QA's Show all choice across two offline readers without sending a full menu."""

import argparse
import sys

from examples.correction_choices_demo import REQUEST, journal
from premisewire import (
    WireError,
    answer_correction_choices,
    answer_expanded_choices,
    canonical,
    correction_choices,
    expand_correction_choices,
    verify_correction_choices,
    verify_expanded_choice,
)


def encode(value):
    return canonical(value).encode()


def send(label, data):
    # Stand in for a private channel between the two readers.
    print(f"{label} sent ({len(data)} bytes).")
    return data


class Reader:
    def __init__(self):
        self.current = journal()
        self.generation = 1
        self.access = dict(writer="qa", latest=self.latest)

    def latest(self):
        # A real host reads the current grant and journal pin on every call.
        return dict(
            pin=self.current.pin,
            writer="qa",
            generation=self.generation,
            scope="correction-choices",
        )

    def expand(self):
        view = expand_correction_choices(self.menu, self.more, self.current, REQUEST, **self.access)
        self.display = encode(view)
        return view["choices"]

    def answer_inputs(self, selection):
        return self.display, self.menu, self.more, self.current, REQUEST, selection


def review(args):
    desk, qa = Reader(), Reader()
    desk.menu = encode(correction_choices(desk.current, REQUEST, view="short", **desk.access))
    qa.menu = send("Short menu", desk.menu)
    short = verify_correction_choices(qa.menu, qa.current, REQUEST, view="short", **qa.access)
    rows = {event.id: event for event in qa.current.events}
    print(f'QA says, "{REQUEST}"')
    print("Which result did you mean?")
    for key in short["choices"]:
        print(key, rows[key].value, rows[key].evidence)

    # The synthetic user explicitly requested Show all on the short menu.
    qa.more = encode(
        answer_correction_choices(qa.menu, qa.current, REQUEST, "all", view="short", **qa.access)
    )
    desk.more = send("Show all reply", qa.more)
    desk.expand()
    choices = qa.expand()
    print("Both readers expanded the list locally. No full menu sent.")
    for key in choices[len(short["choices"]) :]:
        print(key, rows[key].value, rows[key].evidence)
    print("None of these", flush=True)
    if args.select is None and not args.none:
        print("Waiting for QA to choose.")
        return

    # Both hosts know the authenticated choice independently of the packet.
    selection = args.select
    reply = encode(answer_expanded_choices(*qa.answer_inputs(selection), **qa.access))
    if args.scenario == "renewed":
        desk.generation += 1
        print("The host renewed display permission before verification.")
    elif args.scenario == "withdrawn":
        desk.current = journal(withdrawn=True)
        print("QA withdrew the West report before verification.")
    elif args.scenario == "replay":
        reply = qa.more
        print("The earlier Show all reply replaced the final answer.")

    received = send("Final packet", reply)
    checked = verify_expanded_choice(received, *desk.answer_inputs(selection), **desk.access)
    if checked["selection"] is None:
        print('Reviewer asks, "Which run should we look at?"')
    else:
        print(f"QA selected {checked['selection']} for review.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--select", metavar="ID", help="pick a displayed ID, e.g. qa:2")
    answer.add_argument("--none", action="store_true", help='choose "None of these"')
    parser.add_argument(
        "--scenario",
        choices=("current", "renewed", "withdrawn", "replay"),
        default="current",
        help="simulate a change before the reviewer verifies the final answer",
    )
    args = parser.parse_args(argv)
    if args.scenario != "current" and args.select is None and not args.none:
        parser.error("Use --select ID or --none to simulate a failed verification.")
    try:
        review(args)
    except WireError:
        sys.stdout.flush()
        print("Could not verify this choice. No records changed.", file=sys.stderr)
        return 2
    print("No records changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
