"""Two independent local pins are required, even when the closing receipts agree."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import Journal, JournalStore, canonical, cli, parse

SOURCE = """wire 1 release
source runner passed
source lab blocker
rule ship ready <- passed
rule stop !ready <- blocker
"""
POLICY, EVENTS = parse(
    SOURCE
    + """runner:1 + passed "Private build 17."
lab:1 + blocker "Private report 21."
lab:2 - lab:1 "Private report 21 refers to another build."
"""
)
CUTS = [dict(kind="commit", events=[e.id]) for e in EVENTS]
LEFT = Journal(POLICY, "desk", EVENTS, boundaries=CUTS)
RIGHT = Journal(
    POLICY,
    "mirror",
    EVENTS,
    boundaries=[CUTS[0], dict(kind="commit", events=["lab:1", "lab:2"])],
)
PINS = ("--left-target", LEFT.pin, "--right-target", RIGHT.pin)


class ComparisonCLITest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.policy = self.root / "policy.pw"
        self.policy.write_text(SOURCE, encoding="utf-8")
        self.left = self.root / "Private desk #1.db"
        self.right = self.root / "Private desk #2.db"
        for path, journal in ((self.left, LEFT), (self.right, RIGHT)):
            JournalStore(path, POLICY, journal.receiver).apply(journal.update(), target=journal.pin)
        self.ctx = ("desk", str(self.policy), str(self.left), "mirror", str(self.right), "ready")

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def call(self, *args, data=b"", fail=False):
        error = StringIO()
        with TextIOWrapper(BytesIO(), newline="\r\n") as out, TextIOWrapper(BytesIO(data)) as inp:
            with patch("sys.stdin", inp), redirect_stdout(out), redirect_stderr(error):
                try:
                    status = cli.main(["journal", *args])
                except SystemExit as exc:
                    status = exc.code
            out.flush()
            output = out.buffer.getvalue()
        self.assertEqual(status, 2 if fail else 0, error.getvalue())
        self.assertNotIn("Private", error.getvalue())
        self.assertNotIn(b"Private", output)
        if fail:
            self.assertTrue(error.getvalue())
            self.assertEqual(output, b"")
        else:
            self.assertEqual(error.getvalue(), "")
        return output

    def test_both_stores_stay_unchanged_through_exact_comparison_pipe(self):
        before = self.files()
        data = self.call("compare", *self.ctx, *PINS)
        report = json.loads(data)
        self.assertEqual(data, canonical(report).encode())
        self.assertEqual(report["left"]["receipt"], report["right"]["receipt"])
        self.assertEqual(report["verdict"]["result"], "different")
        self.assertEqual(report["verdict"]["first"]["left"]["at"], 2)
        self.assertIsNone(report["verdict"]["first"]["right"])
        self.assertEqual(self.call("verify-comparison", *self.ctx, "-", *PINS, data=data), data)
        self.assertEqual(self.files(), before)
        packet = self.root / "comparison"
        packet.write_bytes(data)
        ctx = ("desk", "-", *self.ctx[2:])
        self.assertEqual(
            self.call("verify-comparison", *ctx, str(packet), *PINS, data=SOURCE.encode()), data
        )
        self.assertEqual(self.files(), {**before, packet.name: data})

    def test_text_from_either_command_requires_the_same_verified_comparison(self):
        from premisewire.journal_comparison import render_comparison

        data = self.call("compare", *self.ctx, *PINS)
        expected = (
            render_comparison(
                data, LEFT, RIGHT, "ready", left_target=LEFT.pin, right_target=RIGHT.pin
            ).encode("utf-8")
            + b"\n"
        )
        self.assertEqual(self.call("compare", *self.ctx, *PINS, "--text"), expected)
        args = ("verify-comparison", *self.ctx, "-", *PINS, "--text")
        self.assertEqual(self.call(*args, data=data), expected)
        forged = json.loads(data)
        forged["verdict"] = dict(first=None, result="same")
        self.call(*args, data=canonical(forged).encode(), fail=True)
        self.call(*args, "--text", data=data, fail=True)

    def test_both_exact_targets_receivers_and_stores_are_required(self):
        before = self.files()
        packet = self.call("compare", *self.ctx, *PINS)
        for op, extra in (("compare", ()), ("verify-comparison", ("-",))):
            for pins in (
                PINS[:2],
                PINS[2:],
                (*PINS, *PINS[:2]),
                (*PINS, *PINS[2:]),
                ("--left-target", LEFT.pins[1], *PINS[2:]),
                (*PINS[:2], "--right-target", RIGHT.pins[1]),
                ("--left-target", RIGHT.pin, "--right-target", LEFT.pin),
            ):
                self.call(op, *self.ctx, *extra, *pins, data=packet, fail=True)
            missing = str(self.root / "Private absent")
            for i, value in (
                (0, "wrong"),
                (3, "wrong"),
                (2, "-"),
                (4, "-"),
                (2, missing),
                (4, missing),
            ):
                args = list(self.ctx)
                args[i] = value
                self.call(op, *args, *extra, *PINS, data=packet, fail=True)
        self.call("verify-comparison", *self.ctx[:-1], "passed", "-", *PINS, data=packet, fail=True)
        self.assertEqual(self.files(), before)

    def test_untrusted_packet_or_malformed_policy_cannot_leak_through_an_error(self):
        args = ("verify-comparison", *self.ctx, "-", *PINS)
        packet = self.call("compare", *self.ctx, *PINS)
        for bad in (b"", packet + b"\n", b"Private", b"Private" + b"x" * (1 << 20)):
            self.call(*args, data=bad, fail=True)
        ctx = ("desk", "-", *self.ctx[2:])
        self.call("verify-comparison", *ctx, "-", *PINS, data=packet, fail=True)
        self.call("compare", *ctx, *PINS, data=b"wire 1 release\nPrivate\n", fail=True)
        self.call("verify-comparison", *self.ctx, str(self.root / "Private"), *PINS, fail=True)
        self.policy.write_text(SOURCE.replace("release", "different"), encoding="utf-8")
        self.call("compare", *self.ctx, *PINS, fail=True)

    def test_unresolvable_journal_path_does_not_leak_a_filesystem_diagnostic(self):
        with patch.object(Path, "resolve", side_effect=RuntimeError("Private symlink loop")):
            self.call("compare", *self.ctx, *PINS, fail=True)

    def test_two_copies_of_one_receiver_cannot_be_exchanged_without_rechecking(self):
        clone = Journal(POLICY, "desk", EVENTS, boundaries=RIGHT.boundaries)
        path = self.root / "replica.db"
        JournalStore(path, POLICY, "desk").apply(clone.update(), target=clone.pin)
        ctx = (*self.ctx[:3], "desk", str(path), "ready")
        pins = ("--left-target", LEFT.pin, "--right-target", clone.pin)
        data = self.call("compare", *ctx, *pins)
        reverse = ("desk", str(self.policy), str(path), "desk", str(self.left), "ready")
        swapped = ("--left-target", clone.pin, "--right-target", LEFT.pin)
        self.assertNotEqual(self.call("compare", *reverse, *swapped), data)
        self.call("verify-comparison", *reverse, "-", *swapped, data=data, fail=True)

    def test_slow_comparison_input_precedes_both_local_snapshots(self):
        packet = self.call("compare", *self.ctx, *PINS)
        read = cli._read_bytes
        left = JournalStore(self.root / "late-left", POLICY, LEFT.receiver)
        right = JournalStore(self.root / "late-right", POLICY, RIGHT.receiver)
        ctx = ("desk", str(self.policy), str(left.path), "mirror", str(right.path), "ready")

        def deliver(file, *args):
            if file == "-":
                self.assertEqual(args, (1 << 20,))
                left.apply(LEFT.update(), target=LEFT.pin)
                right.apply(RIGHT.update(), target=RIGHT.pin)
            return read(file, *args)

        with patch.object(cli, "_read_bytes", deliver):
            self.assertEqual(self.call("verify-comparison", *ctx, "-", *PINS, data=packet), packet)
