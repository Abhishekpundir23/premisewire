"""Compare review order for separate map exports and a joint release."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def review(folder, *, limit, linked, revoked=False):
    queue = pw.CorrectionQueue.create(folder / "review.sqlite")
    # One authenticated caller has two East reviews and two later West follow-ups.
    choices = {"east-a": "qa:4", "east-b": "qa:4", "west-a": "qa:5", "west-b": "qa:5"}
    desks = {name: Reader() for name in choices}
    packets = {name: prepare(queue, desks[name], name, pick) for name, pick in choices.items()}
    allowed = set(choices)

    def route(caller, action):
        # Only the host knows which exports must be reviewed together.
        if caller != "qa" or action not in choices:
            return None
        west = action in ("west-a", "west-b")
        group = "joint" if linked else ("west" if west else "east")
        return pw.CorrectionRoute(action, group=group, followup=west)

    def authorize(caller, action, packet):
        return caller == "qa" and action in allowed and packet == packets[action]

    def resolve(caller, action):
        if caller != "qa" or action not in allowed:
            return None
        desk = desks[action]
        return pw.CorrectionAction(
            desk.current,
            REQUEST,
            choices[action],
            conversation=action,
            stage="expanded",
            **desk.access,
        )

    with (
        pw.CorrectionOutbox.create(folder / "outbox.sqlite", authorize) as box,
        pw.CorrectionReceiver(queue, resolve, capacity=1) as receiver,
    ):
        turns = pw.CorrectionTurns(box, route, limit=limit)
        replies = [pw.OutboxEntry(data, caller="qa", action=name) for name, data in packets.items()]
        if not pw.enqueue_corrections(box, replies):
            raise pw.WireError("outbox full")
        if revoked:
            allowed.remove("east-a")

        deadline = monotonic() + 10
        while box.pending:
            if monotonic() >= deadline:
                raise pw.WireError("review timed out")
            for update in turns.pump(receiver):
                if update.status in ("denied", "uncertain"):
                    print(f"{update.action}    {update.status}", flush=True)
                    raise pw.WireError("delivery needs review")
            sleep(0.001)

    entries = queue.entries()
    saved = {row["conversation"]: row["selection"] for row in entries}
    if len(entries) != len(choices) or saved != choices:
        raise pw.WireError("review choices changed")
    return [row["conversation"] for row in entries]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("compare", "revoked"), default="compare")
    args = parser.parse_args(argv)
    cases = [
        ("Strict order", 0, False),
        ("Separate exports", 1, False),
        ("Joint release", 1, True),
    ]
    revoked = args.scenario == "revoked"
    if revoked:
        print("QA lost permission for east-a before review of the joint release.")
        cases = cases[-1:]
    else:
        print("QA saved two East replies followed by two West follow-ups.")
    for label, limit, linked in cases:
        with TemporaryDirectory() as folder:
            try:
                order = review(Path(folder), limit=limit, linked=linked, revoked=revoked)
            except pw.WireError:
                print("Check the outbox and review log before continuing.", file=sys.stderr)
                return 2
            print(f"{label:<20}{'  '.join(order)}")
    print("All four choices matched in every review log.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
