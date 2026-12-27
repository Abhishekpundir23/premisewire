"""Retry an Atlas QA answer after reopening a temporary local review queue."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.correction_choices_demo import REQUEST, journal
from examples.correction_expansion_demo import Reader, encode
from premisewire import (
    CorrectionQueue,
    WireError,
    answer_correction_choices,
    answer_expanded_choices,
    correction_choices,
    correction_submission,
    verify_correction_choices,
)


def packet(reply, conversation, stage):
    return encode(correction_submission(reply, conversation=conversation, stage=stage))


def receive(queue, desk, data, conversation, stage, selection):
    # The host knows the authenticated action independently of the received bytes.
    return queue.submit(
        data,
        desk.current,
        REQUEST,
        selection,
        conversation=conversation,
        stage=stage,
        **desk.access,
    )


def prepare(queue, desk, conversation, selection):
    qa = Reader()
    qa.menu = encode(correction_choices(desk.current, REQUEST, view="short", **desk.access))
    queue.register(conversation, qa.menu, desk.current, REQUEST, view="short", **desk.access)
    verify_correction_choices(qa.menu, qa.current, REQUEST, view="short", **qa.access)

    # QA explicitly requests Show all in each conversation.
    qa.more = encode(
        answer_correction_choices(qa.menu, qa.current, REQUEST, "all", view="short", **qa.access)
    )
    receive(queue, desk, packet(qa.more, conversation, "short"), conversation, "short", "all")
    qa.expand()
    reply = encode(answer_expanded_choices(*qa.answer_inputs(selection), **qa.access))
    return packet(reply, conversation, "expanded")


def review(path, scenario, selection):
    desk = Reader()
    queue = CorrectionQueue.create(path)
    first = prepare(queue, desk, "atlas-a", selection)
    second = prepare(queue, desk, "atlas-b", selection)
    print("QA opened the same midnight map export question twice.")
    print(f"QA expanded both lists. The queue contains {len(queue.entries())} entries.")
    print("QA chose East (qa:4) twice." if selection else "QA chose None of these twice.")

    destination = "atlas-a"
    if scenario == "crossed":
        destination = "atlas-b"
        print("The atlas-a packet arrived in atlas-b.")
    elif scenario == "withdrawn":
        desk.current = journal(withdrawn=True)
        print("QA withdrew West before the first answer arrived.")

    # Simulate a lost acknowledgement. The worker restarts with only the original delivery.
    receive(queue, desk, first, destination, "expanded", selection)
    print("The first acknowledgement was lost. Reopening the queue.")
    queue = CorrectionQueue(path)
    if scenario == "renewed":
        desk.generation += 1
        print("Display permission changed before the retry.")

    for name, data in (("atlas-a", first), ("atlas-b", second)):
        result = receive(queue, desk, data, name, "expanded", selection)
        print(f"{name} returned {result['outcome']} for entry {result['sequence']}.")
    print(f"{len(queue.entries())} entries for review. The journal is read-only.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--scenario", choices=("retry", "crossed", "withdrawn", "renewed"), default="retry"
    )
    parser.add_argument("--none", action="store_true", help="request clarification in both cases")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as directory:
        try:
            review(Path(directory) / "review.sqlite", args.scenario, None if args.none else "qa:4")
        except WireError:
            sys.stdout.flush()
            print("Could not verify this delivery. The journal is read-only.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
