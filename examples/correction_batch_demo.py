"""Recover two map review replies after losing the result of a group save."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def review(folder, scenario):
    log, path = folder / "review.sqlite", folder / "outbox.sqlite"
    queue = pw.CorrectionQueue.create(log)
    # The host retains its authenticated choices and exact submissions across restarts.
    choices = {"atlas": "qa:4", "birch": "qa:5"}
    desks = {name: Reader() for name in choices}
    packets = {name: prepare(queue, desks[name], name, pick) for name, pick in choices.items()}
    entries = [pw.OutboxEntry(data, caller=name, action="pick") for name, data in packets.items()]
    allowed = set(choices)

    def authorize(caller, action, packet):
        return caller in allowed and action == "pick" and packet == packets[caller]

    def resolve(caller, action):
        if caller not in allowed or action != "pick":
            return None
        desk = desks[caller]
        return pw.CorrectionAction(
            desk.current,
            REQUEST,
            choices[caller],
            conversation=caller,
            stage="expanded",
            **desk.access,
        )

    print("Atlas chose East. Birch chose West. Saving both replies together.")
    with pw.CorrectionOutbox.create(path, authorize, capacity=2) as box:
        # Simulate losing the return value before the host can start delivery.
        pw.enqueue_corrections(box, entries)

    print("Save result lost. Reopening the outbox.")
    with pw.CorrectionOutbox(path, authorize) as box:
        saved = pw.retained_corrections(box, entries)
        if saved != tuple(pw.CorrectionDelivery(name, "pick", "ready") for name in choices):
            raise pw.WireError("check the original submissions before continuing")
        print("Both replies are ready. No need to send the batch again.")

        if scenario == "revoked":
            allowed.remove("birch")
            print("Birch lost permission before delivery.")

        with pw.CorrectionReceiver(pw.CorrectionQueue(log), resolve, capacity=2) as receiver:
            attempts = box.pump(receiver)
        # Both callers fit in one pass. Collect the tickets after the receiver drains.
        results = {u.caller: u for u in attempts + box.pump(receiver)}
        for name in choices:
            update = results.get(name)
            if update and update.status == "confirmed":
                receipt = update.receipt
                print(f"{name.title()}    {receipt['outcome']}    entry {receipt['sequence']}")
            elif update and update.status == "denied":
                print(f"{name.title()}    denied")
            else:
                raise pw.WireError("check the original review log")
        print(f"Outstanding replies    {box.pending}", flush=True)
        return box.items()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("restart", "revoked"), default="restart")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            held = review(Path(folder), args.scenario)
        except pw.WireError:
            print("Check the outbox and review log before retrying.", file=sys.stderr)
            return 2
        for item in held:
            print(f"{item.caller.title()} needs review.", file=sys.stderr)
        return 2 if held else 0


if __name__ == "__main__":
    raise SystemExit(main())
