"""Show complete export sections under one live permission decision."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_group_demo import approve, grant


def review(root, *, changed):
    goals = ("east.pass", "north.pass", "south.pass", "west.pass")
    policy = pw.Policy("exports", dict(qa=goals, audit=goals), ())
    source = pw.Replica(root / "source.db", policy)
    queue = pw.CorrectionQueue.create(root / "queue.db")
    approvals, permissions = {}, {}
    for i, goal in enumerate(goals):
        original = approve(source, queue, goal, i)
        row = grant(original)
        approvals[row["correction"]] = original
        permissions[row["correction"]] = row

    east, north, south, west = approvals
    sections = ((east,), (north, south), (west,))
    del permissions[south]  # North and South must be shown together.

    def latest():
        # A single synchronous host controls publication, permissions and display.
        rows = []
        for section in sections:
            if all(key in permissions for key in section):
                rows.extend(permissions[key].copy() for key in section)
        if not rows:
            return None
        return dict(
            scope="correction-group", receiver="desk", pin=source.journal("desk").pin, grants=rows
        )

    with ExitStack() as stack:
        readers = {}

        def resolve(key):
            if changed and key == west:
                # Access to an earlier section changes while opening a later one.
                permissions.pop(east, None)
            if key not in readers:
                readers[key] = stack.enter_context(pw.prepare_correction(**approvals[key]))
            return readers[key]

        def show():
            panel = pw.correction_panel(
                sections, source.journal("desk"), latest=latest, resolve=resolve
            )
            print("    ".join(f"{row['goal']} {row['status']}" for row in panel["answers"]))

        show()
        source.record("audit", "assert", "!east.pass", "Audit found a missing tile.")
        print("Audit published a report. The desk requested a fresh panel.")
        show()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--scenario", choices=("steady", "changed"), default="steady")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder:
        try:
            review(Path(folder), changed=args.scenario == "changed")
        except pw.WireError:
            print("Current correction panel unavailable.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
