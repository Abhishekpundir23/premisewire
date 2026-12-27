"""Deliver a fictional QA reply after a busy reviewer and a lost receipt."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def review(folder, scenario):
    log, outbox = folder / "review.sqlite", folder / "outbox.sqlite"
    queue = pw.CorrectionQueue.create(log)
    started, release = Event(), Event()
    # The host retains the original actions independently of both databases.
    desks = {"atlas": Reader(), "birch": Reader()}
    packets = {name: prepare(queue, desk, name, "qa:4") for name, desk in desks.items()}
    route = dict(caller="birch", action="pick")
    permitted = True

    def authorize(caller, action, packet):
        return permitted and (caller, action, packet) == ("birch", "pick", packets["birch"])

    def resolve(caller, action):
        if action != "pick" or caller not in desks:
            return None
        if caller == "atlas":
            started.set()
            if not release.wait(10):
                return None
        desk = desks[caller]
        return pw.CorrectionAction(
            desk.current, REQUEST, "qa:4", conversation=caller, stage="expanded", **desk.access
        )

    def step(box, receiver, expected):
        updates = box.pump(receiver)
        if len(updates) != 1 or updates[0].status != expected:
            raise pw.WireError("unexpected delivery state")
        return updates[0].receipt

    # Immediate retries are deterministic here because the demo controls the other caller.
    with (
        pw.CorrectionOutbox.create(outbox, authorize, capacity=1, policy="immediate") as box,
        pw.CorrectionReceiver(queue, resolve, capacity=1) as receiver,
    ):
        try:
            atlas = receiver.offer(packets["atlas"], caller="atlas", action="pick")
            if atlas is None or not started.wait(10):
                raise pw.WireError("Atlas lookup unavailable")
            if not box.enqueue(packets["birch"], **route):
                raise pw.WireError("outbox full")
            print("Atlas is in service. Birch saved its reply in the outbox.")
            step(box, receiver, "busy")
            print("Reviewer busy. Birch will retry.")
            if scenario == "revoked":
                permitted = False
                print("Permission revoked while Birch waited.")
        finally:
            release.set()
        atlas.result()
        if not permitted:
            step(box, receiver, "denied")
            print("Birch    denied")
            raise pw.WireError("permission revoked")
        step(box, receiver, "pending")
        # Drain the receiver but close the outbox before collecting its ticket.

    print("Birch missed its receipt. Reopening the outbox.")
    queue = pw.CorrectionQueue(log)
    with pw.CorrectionOutbox(outbox, authorize) as box:
        if box.items() != (pw.CorrectionDelivery(**route, status="uncertain"),):
            raise pw.WireError("unexpected outstanding reply")
        print("Birch    uncertain")
        # The host still has the same binding. Recovery checks permission again.
        box.recover(**route)
        with pw.CorrectionReceiver(queue, resolve, capacity=1) as receiver:
            step(box, receiver, "pending")
        receipt = step(box, receiver, "confirmed")
        print(f"Birch    {receipt['outcome']}    entry {receipt['sequence']}")
        print(f"Outstanding replies    {box.pending}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("retry", "revoked"), default="retry")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder), args.scenario)
        except pw.WireError:
            sys.stdout.flush()
            print("Delivery stopped. No receipt for Birch.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
