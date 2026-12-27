"""Confirm a saved reply while a second SQLite connection holds the writer reservation."""

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader
from examples.correction_queue_demo import prepare


def review(path, scenario):
    desk = Reader()
    queue = pw.CorrectionQueue.create(path)
    data = prepare(queue, desk, "atlas", "qa:4")
    route = dict(conversation="atlas", stage="expanded")
    original = data, desk.current, REQUEST, "qa:4"
    if scenario == "missing":
        print("The first answer never reached the reviewer.")
        result = pw.submit_read_first(queue, *original, **route, **desk.access)
    else:
        queue.submit(*original, **route, **desk.access)
        print("QA chose East. The confirmation was lost.")
        if scenario == "renewed":
            desk.generation += 1
            print("Display permission changed before the retry.")
        queue = pw.CorrectionQueue(path)
        with closing(sqlite3.connect(path)) as other:
            other.execute("BEGIN IMMEDIATE")
            print("Another connection holds the writer reservation.")
            result = pw.submit_read_first(queue, *original, **route, **desk.access)
            print("The retry finished before the reservation was released.")
    print(f"Received {result['outcome']} for entry {result['sequence']}.")
    print(f"Review entries after retry    {len(queue.entries())}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("saved", "missing", "renewed"), default="saved")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder) / "review.sqlite", args.scenario)
        except pw.WireError:
            sys.stdout.flush()
            print("Could not verify the retry. No acknowledgement returned.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
