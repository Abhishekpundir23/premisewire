"""Gap analysis rechecks both SQLite snapshots and the entire packet before output."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.journal_gaps_demo import POLICY, replacement
from premisewire import JournalStore, canonical, cli, render_gap_analysis


class GapCLITest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        source = self.root / "checkout.pw"
        source.write_text(POLICY, encoding="utf-8")
        policy, self.left, self.right = replacement()
        a, b = self.root / "Private #1.db", self.root / "Private #2.db"
        for db, desk in ((a, self.left), (b, self.right)):
            JournalStore(db, policy, desk.receiver).apply(desk.update(), target=desk.pin)
        self.ctx = ("qa", str(source), str(a), "release", str(b), "ready")
        self.pins = ("--left-target", self.left.pin, "--right-target", self.right.pin)

    def files(self):
        return {path.name: path.read_bytes() for path in self.root.iterdir()}

    def call(self, *args, data=b"", fail=False):
        err = StringIO()
        with TextIOWrapper(BytesIO(), newline="\r\n") as out, TextIOWrapper(BytesIO(data)) as inp:
            with patch("sys.stdin", inp), redirect_stdout(out), redirect_stderr(err):
                try:
                    status = cli.main(["journal", *args])
                except SystemExit as exc:
                    status = exc.code
            out.flush()
            result = out.buffer.getvalue()
        self.assertEqual(status, 2 if fail else 0, err.getvalue())
        self.assertNotIn("Private", err.getvalue())
        self.assertEqual(bool(err.getvalue()), fail)
        if fail:
            self.assertEqual(result, b"")
        return result

    def test_checked_history_and_inference_survive_pipe_and_file_without_writing(self):
        before = self.files()
        data = self.call("analyze-gaps", *self.ctx, *self.pins)
        report = json.loads(data)
        self.assertEqual(canonical(report).encode(), data)
        self.assertNotIn(b"Original run passed.", data)
        observed = self.call("compare", *self.ctx, *self.pins)
        self.assertEqual(canonical(report["observed"]).encode(), observed)
        self.assertEqual(report["observed"]["verdict"]["result"], "uncertain")
        self.assertEqual(report["schedules"], dict(left=2, right=1))
        self.assertEqual(report["verdict"], dict(result="same", left=1, right=1, shared=1))
        self.assertEqual(report["evidence"], dict(result="uncertain", left=2, right=1, shared=1))
        self.assertEqual(self.call("verify-gaps", *self.ctx, "-", *self.pins, data=data), data)
        packet = self.root / "analysis.json"
        packet.write_bytes(data)
        ctx = ("qa", "-", *self.ctx[2:])
        checked = self.call("verify-gaps", *ctx, str(packet), *self.pins, data=POLICY.encode())
        self.assertEqual(checked, data)
        self.assertEqual(self.files(), {**before, packet.name: data})

    def test_text_rechecks_the_observation_and_the_inference(self):
        data = self.call("analyze-gaps", *self.ctx, *self.pins)
        text = render_gap_analysis(
            data,
            self.left,
            self.right,
            "ready",
            left_target=self.left.pin,
            right_target=self.right.pin,
        )
        args = ("verify-gaps", *self.ctx, "-", *self.pins, "--text")
        expected = text.encode() + b"\n"
        self.assertEqual(self.call(*args, data=data), expected)
        self.assertEqual(self.call("analyze-gaps", *self.ctx, *self.pins, "--text"), expected)
        self.assertNotIn(b"Original run passed.", expected)
        forged = json.loads(data)
        forged["verdict"]["result"] = "different"
        self.call(*args, data=canonical(forged).encode(), fail=True)
        forged = json.loads(data)
        forged["observed"]["left"]["gaps"] = []
        self.call(*args, data=canonical(forged).encode(), fail=True)
        self.call(*args, "--text", data=data, fail=True)

    def test_wrong_format_or_ambiguous_input_withholds_output(self):
        args = ("verify-gaps", *self.ctx, "-", *self.pins)
        data = self.call("analyze-gaps", *self.ctx, *self.pins)
        comparison = self.call("compare", *self.ctx, *self.pins)
        for bad in (comparison, b"", data + b"\n", b"Private" + b"x" * (1 << 20)):
            self.call(*args, data=bad, fail=True)
        self.call("verify-comparison", *self.ctx, "-", *self.pins, data=data, fail=True)
        self.call("verify-gaps", "qa", "-", *self.ctx[2:], "-", *self.pins, data=data, fail=True)
        self.call("verify-gaps", *self.ctx[:-1], "passed", "-", *self.pins, data=data, fail=True)

    def test_verifier_waits_for_the_whole_packet_before_reading_either_snapshot(self):
        data = self.call("analyze-gaps", *self.ctx, *self.pins)
        policy, left, right = replacement()
        qa = JournalStore(self.root / "late-qa.db", policy, "qa")
        release = JournalStore(self.root / "late-release.db", policy, "release")
        ctx = ("qa", self.ctx[1], str(qa.path), "release", str(release.path), "ready")
        read = cli._read_bytes

        def deliver(path, *args):
            if path == "-":
                self.assertEqual(args, (1 << 20,))
                qa.apply(left.update(), target=left.pin)
                release.apply(right.update(), target=right.pin)
            return read(path, *args)

        with patch.object(cli, "_read_bytes", deliver):
            self.assertEqual(self.call("verify-gaps", *ctx, "-", *self.pins, data=data), data)

    def test_both_pins_and_readable_expected_databases_are_required(self):
        before = self.files()
        data = self.call("analyze-gaps", *self.ctx, *self.pins)
        for op, extra in (("analyze-gaps", ()), ("verify-gaps", ("-",))):
            for pins in (
                self.pins[:2],
                self.pins[2:],
                (*self.pins, *self.pins[:2]),
                ("--left-target", self.left.pins[1], *self.pins[2:]),
                (*self.pins[:2], "--right-target", self.right.pins[1]),
            ):
                self.call(op, *self.ctx, *extra, *pins, data=data, fail=True)
            missing = str(self.root / "Private missing.db")
            for index, bad in ((0, "other"), (2, "-"), (3, "other"), (4, missing)):
                ctx = list(self.ctx)
                ctx[index] = bad
                self.call(op, *ctx, *extra, *self.pins, data=data, fail=True)
        self.assertEqual(self.files(), before)
