"""Compare delivery sizes and retry a compact Atlas correction after a lost confirmation."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST, journal
from examples.correction_expansion_demo import Reader, encode
from examples.correction_queue_demo import packet, receive

NAME = "atlas-a"


def prepare(queue, desk, selection):
    qa = Reader()
    qa.menu = encode(pw.correction_choices(desk.current, REQUEST, view="short", **desk.access))
    queue.register(NAME, qa.menu, desk.current, REQUEST, view="short", **desk.access)
    pw.verify_correction_choices(qa.menu, qa.current, REQUEST, view="short", **qa.access)

    # The writer explicitly chose Show all, then an ID or None.
    qa.more = encode(
        pw.answer_correction_choices(qa.menu, qa.current, REQUEST, "all", view="short", **qa.access)
    )
    qa.expand()
    final = encode(pw.answer_expanded_choices(*qa.answer_inputs(selection), **qa.access))
    return qa.menu, qa.more, final


def options(reply, stage):
    envelope = packet(reply, NAME, stage)
    frame = pw.pack_correction_submission(envelope, conversation=NAME, stage=stage)
    return frame, envelope, reply


def deliver(queue, desk, frame, stage, selection, destination=NAME):
    # The receiver already knows the authenticated route and action.
    restored = pw.unpack_correction_submission(frame, conversation=destination, stage=stage)
    return receive(queue, desk, restored, destination, stage, selection)


def review(path, scenario, selection):
    desk = Reader()
    queue = pw.CorrectionQueue.create(path)
    menu, more, final = prepare(queue, desk, selection)
    expand = options(more, "short")
    choose = options(final, "expanded")

    print(f"Atlas sent a {len(menu)}-byte menu. QA asked to see all reports.")
    deliver(queue, desk, expand[0], "short", "all")
    print("QA chose East (qa:4)." if selection else "QA chose None of these.")
    destination = NAME
    if scenario == "crossed":
        destination = "atlas-b"
        print("The final frame reached a different conversation.")
    elif scenario == "withdrawn":
        desk.current = journal(withdrawn=True)
        print("QA withdrew West before the final frame arrived.")
    deliver(queue, desk, choose[0], "expanded", selection, destination)

    print("Confirmation lost. Reopening the queue and retrying the same frame.")
    queue = pw.CorrectionQueue(path)
    if scenario == "renewed":
        desk.generation += 1
        print("Display permission changed before the retry.")
    result = deliver(queue, desk, choose[0], "expanded", selection)
    print(f"Retry returned {result['outcome']} for entry {result['sequence']}.")
    print(f"Review entries after retry    {len(queue.entries())}")

    print("Bytes including the menu, Show all, answer and retry")
    for label, first, last in zip(
        ("PWS1", "Routed JSON", "JSON with route supplied separately"), expand, choose, strict=True
    ):
        total = len(menu) + len(first) + 2 * len(last)
        print(f"{label}    {len(menu)} + {len(first)} + {len(last)} + {len(last)} = {total}")
    print("Only PWS1 carried the replies. The journal is read-only.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--none", action="store_true", help="choose None of these")
    parser.add_argument(
        "--scenario", choices=("retry", "crossed", "withdrawn", "renewed"), default="retry"
    )
    args = parser.parse_args(argv)
    with TemporaryDirectory() as directory:
        try:
            review(Path(directory) / "review.sqlite", args.scenario, None if args.none else "qa:4")
        except pw.WireError:
            sys.stdout.flush()
            print("Could not verify this delivery. The journal is read-only.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
