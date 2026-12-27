"""Recover a lost receipt and retry a busy delivery at three fictional QA desks."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def review(path, scenario):
    queue = pw.CorrectionQueue.create(path)
    # Each authenticated caller chose East in a separate expanded conversation.
    bindings = {
        ("atlas", "pick"): (Reader(), "map-a"),
        ("birch", "pick"): (Reader(), "map-b"),
        ("cedar", "pick"): (Reader(), "map-c"),
    }
    packets = {
        caller: prepare(queue, desk, name, "qa:4") for (caller, _), (desk, name) in bindings.items()
    }
    started, release = Event(), Event()

    def resolve(caller, action):
        if (caller, action) not in bindings:
            return None
        if caller == "atlas":
            # The main thread controls a slow lookup independently of the receiver.
            started.set()
            if not release.wait(10):
                return None
        desk, name = bindings[caller, action]
        return pw.CorrectionAction(
            desk.current, REQUEST, "qa:4", conversation=name, stage="expanded", **desk.access
        )

    def offer(receiver, caller):
        return receiver.offer(packets[caller], caller=caller, action="pick")

    with pw.CorrectionReceiver(queue, resolve, capacity=2, per_caller=1) as receiver:
        try:
            # Atlas stops listening. The writer can still complete its request.
            if offer(receiver, "atlas") is None or not started.wait(10):
                raise pw.WireError("Atlas lookup unavailable")
            birch = offer(receiver, "birch")
            if birch is None or offer(receiver, "cedar") is not None:
                raise pw.WireError("unexpected admission")
            print(f"Atlas is in service. Birch is waiting. Pending requests    {receiver.pending}")
            print("Receiver full. Cedar kept its packet.")
            if scenario == "renewed":
                bindings["birch", "pick"][0].generation += 1
                print("Birch's display permission changed while waiting.")
        finally:
            release.set()
        receipt = birch.result()
        print(f"Birch    {receipt['outcome']}    entry {receipt['sequence']}")

    print("Atlas missed its receipt. Reopening the same database.")
    queue = pw.CorrectionQueue(path)
    with pw.CorrectionReceiver(queue, resolve, capacity=2, per_caller=1) as receiver:
        for caller in ("atlas", "cedar"):
            ticket = offer(receiver, caller)
            if ticket is None:
                raise pw.WireError("receiver busy")
            result = ticket.result()
            print(f"{caller.title()}    {result['outcome']}    entry {result['sequence']}")
    print(f"Review entries after restart    {len(queue.entries())}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("retry", "renewed"), default="retry")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder) / "review.sqlite", args.scenario)
        except pw.WireError:
            sys.stdout.flush()
            print("Could not verify this delivery. Withhold its receipt.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
