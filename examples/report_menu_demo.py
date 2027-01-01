"""Ask which visible export to check. Try --interactive or --scenario revoked."""

import argparse
import sys
from contextlib import ExitStack
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_group_demo import approve, grant


def wire(obj):
    return pw.canonical(obj).encode()


class Desk:
    """One synchronous host owns publication, permission, confirmation and display."""

    def __init__(self, root, stack, labels):
        self.goals = tuple(f"report{i}.pass" for i in range(len(labels)))
        policy = pw.Policy("reports", dict(qa=self.goals, audit=self.goals), ())
        self.source = pw.Replica(root / "source.db", policy)
        self.queue = pw.CorrectionQueue.create(root / "review.db")
        self.edits = [approve(self.source, self.queue, g, i) for i, g in enumerate(self.goals)]
        self.grants = [grant(e) for e in self.edits]
        self.catalog = tuple(
            (g["correction"], label) for g, label in zip(self.grants, labels, strict=True)
        )
        self.layout = tuple((key,) for key, _ in self.catalog)
        self.visible = set(range(len(labels) - 1))
        self._stack = stack
        self._readers = {}

    def latest(self):
        grants = [g.copy() for i, g in enumerate(self.grants) if i in self.visible]
        if not grants:
            return None
        return dict(
            scope="correction-group",
            receiver="desk",
            pin=self.source.journal("desk").pin,
            grants=grants,
        )

    def resolve(self, key):
        if key not in self._readers:
            i = next(i for i, (k, _) in enumerate(self.catalog) if k == key)
            self._readers[key] = self._stack.enter_context(pw.prepare_correction(**self.edits[i]))
        return self._readers[key]

    def capture(self):
        current = self.source.journal("desk")
        panel = pw.correction_panel(self.layout, current, latest=self.latest, resolve=self.resolve)
        return dict(
            panel=wire(panel),
            current=current,
            catalog=self.catalog,
            latest=self.latest,
            resolve=self.resolve,
        )


def review(desk, scenario, interactive):
    question = "Which file shows how long the print jobs waited?"
    request_id = token_hex(16)
    offer = pw.report_menu(question, request_id, **desk.capture())
    original = wire(offer)
    print(question)
    for i, label in enumerate(offer["labels"], 1):
        print(f"{i}. {label}")
    print("0. None of these")
    if interactive:
        try:
            reply = input("Choose a report number > ").strip()
        except EOFError:
            reply = "0"
        choices = {"0": None, **{str(i): name for i, name in enumerate(offer["labels"], 1)}}
        if reply not in choices:
            print("No valid choice. No answer shown.", file=sys.stderr)
            return 2
        selection = choices[reply]
    else:
        selection = "Print Queue Delays"
        print(f"Example user chose {selection}.")

    if scenario == "revoked":
        desk.visible.remove(1)
    elif scenario == "corrected":
        approve(desk.source, desk.queue, desk.goals[1], len(desk.edits))

    result = pw.answer_report(original, selection, question, request_id, **desk.capture())
    if result is None:
        print("No report selected.")
    else:
        print(
            f"{result['label']} is {result['status']} ({result['support']} for, {result['opposition']} against)."
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--scenario", choices=("steady", "revoked", "corrected"), default="steady")
    args = parser.parse_args(argv)
    with TemporaryDirectory() as folder, ExitStack() as stack:
        labels = (
            "Print Queue",
            "Print Queue Delays",
            "Failed Prints",
            "Filament Usage",
            "Maintenance",
        )
        desk = Desk(Path(folder), stack, labels)
        try:
            return review(desk, args.scenario, args.interactive)
        except pw.WireError:
            print("Current report unavailable. Start again with a fresh menu.", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
