"""The CLI reads a pinned snapshot and verifies exact bytes without writing a save."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import Journal, JournalStore, canonical, cli, parse
from premisewire.journal_brief import MAX_BRIEF, decision_brief, render_brief

SOURCE = """wire 1 release
source runner passed
source lab blocker
rule ship ready <- passed
rule stop !ready <- blocker
runner:1 + passed "Internal build 17 passed."
lab:1 + blocker "Private report 21."
lab:2 - lab:1 "Private report 21 refers to another build."
"""
POLICY, EVENTS = parse(SOURCE)
CUTS = [dict(kind="commit", events=[e.id]) for e in EVENTS]
END = Journal(POLICY, "desk", EVENTS, boundaries=CUTS)
SINCE = END.pins[1]
PINS = ("--since", SINCE, "--target", END.pin)


class BriefCLITest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "release.pw"
        self.source.write_text(SOURCE, encoding="utf-8")
        self.db = self.root / "Private desk #1.db"
        JournalStore(self.db, POLICY, "desk").apply(END.update(), target=END.pin)
        self.context = ("desk", str(self.source), str(self.db), "ready")

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def call(self, *args, data=b"", fail=False):
        error = StringIO()
        # The packet must survive a pipeline even when the text wrapper translates LF.
        with TextIOWrapper(BytesIO(), newline="\r\n") as out, TextIOWrapper(BytesIO(data)) as inp:
            with patch("sys.stdin", inp), redirect_stdout(out), redirect_stderr(error):
                try:
                    status = cli.main(["journal", *args])
                except SystemExit as exc:
                    status = exc.code
            out.flush()
            raw = out.buffer.getvalue()
        self.assertEqual(status, 2 if fail else 0, error.getvalue())
        self.assertNotIn("Private", error.getvalue())
        self.assertNotIn(b"Private", raw)
        if fail:
            self.assertTrue(error.getvalue())
            self.assertEqual(raw, b"")
        else:
            self.assertEqual(error.getvalue(), "")
        return raw

    def test_exact_packet_and_report_from_file_or_pipe_leave_store_unchanged(self):
        before = self.files()
        data = self.call("brief", *self.context, *PINS)
        self.assertEqual(data, decision_brief(END, "ready", since=SINCE, target=END.pin))
        self.assertEqual(data, canonical(json.loads(data)).encode())
        self.assertEqual(json.loads(data)["outcome"], "returned")
        out = self.call("verify-brief", *self.context, "-", *PINS, data=data)
        self.assertEqual(out, data + b"\n")
        self.assertEqual(self.files(), before)
        packet = self.root / "brief"
        packet.write_bytes(data)
        from_pipe = ("desk", "-", str(self.db), "ready")
        self.assertEqual(
            self.call("verify-brief", *from_pipe, str(packet), *PINS, data=SOURCE.encode()), out
        )
        self.assertEqual(self.files(), {**before, packet.name: data})

    def test_text_uses_only_the_verified_brief(self):
        data = self.call("brief", *self.context, *PINS)
        before = self.files()
        args = ("verify-brief", *self.context, "-", *PINS, "--text")
        output = self.call(*args, data=data)
        expected = render_brief(data, END, "ready", since=SINCE, target=END.pin)
        self.assertEqual(output, expected.encode("utf-8") + b"\n")
        self.assertIn(b"ready at desk", output)
        self.assertIn(END.pin.encode(), output)
        altered = json.loads(data)
        altered["changes"][0]["added"] = ["Private:1"]
        self.call(*args, data=canonical(altered).encode(), fail=True)
        self.call(*args, "--text", data=data, fail=True)
        self.call("brief", *self.context, *PINS, "--text", fail=True)
        self.assertEqual(self.files(), before)

    def test_refuse_wrong_or_ambiguous_context_and_absent_database(self):
        before = self.files()
        packet = self.call("brief", *self.context, *PINS)
        for op, extra in (("brief", ()), ("verify-brief", ("-",))):
            for pins in (
                PINS[:2],
                PINS[2:],
                (*PINS, *PINS[:2]),
                (*PINS, *PINS[2:]),
                ("--since", "0" * 64, *PINS[2:]),
                (*PINS[:2], "--target", SINCE),
            ):
                self.call(op, *self.context, *extra, *pins, data=packet, fail=True)
            for path in ("-", str(self.root / "missing")):
                args = ("desk", str(self.source), path, "ready")
                self.call(op, *args, *extra, *PINS, data=packet, fail=True)
        self.call("verify-brief", "desk", "-", str(self.db), "ready", "-", *PINS, fail=True)
        self.call(
            "verify-brief",
            *self.context,
            "-",
            "--since",
            END.pins[0],
            *PINS[2:],
            data=packet,
            fail=True,
        )
        self.call("verify-brief", *self.context[:-1], "passed", "-", *PINS, data=packet, fail=True)
        self.assertEqual(self.files(), before)

    def test_packet_limit_and_tampering_fail_without_echoing_input(self):
        data = self.call("brief", *self.context, *PINS)
        altered = json.loads(data)
        altered["changes"][0]["added"] = ["Private:1"]
        before = self.files()
        for bad in (b"", data + b"\n", canonical(altered).encode(), b"Private" + b"x" * MAX_BRIEF):
            self.call("verify-brief", *self.context, "-", *PINS, data=bad, fail=True)
        self.call(
            "brief",
            "desk",
            "-",
            str(self.db),
            "ready",
            *PINS,
            data=b"wire 1 pilot\nPrivate evidence\n",
            fail=True,
        )
        self.assertEqual(self.files(), before)

    def test_slow_packet_does_not_pin_a_snapshot_before_the_read(self):
        path = self.root / "second.db"
        desk = JournalStore(path, POLICY, "desk")
        opening = Journal(POLICY, "desk", EVENTS[:1], boundaries=CUTS[:1])
        desk.apply(opening.update(), target=SINCE)
        request = decision_brief(opening, "ready", since=opening.pins[0], target=SINCE)
        read = cli._read_bytes

        def deliver_packet(file, *args):
            if file == "-":
                self.assertEqual(args, (MAX_BRIEF,))
                desk.apply(END.update(SINCE), target=END.pin)
            return read(file, *args)

        with patch.object(cli, "_read_bytes", deliver_packet):
            self.call(
                "verify-brief",
                "desk",
                str(self.source),
                str(path),
                "ready",
                "-",
                "--since",
                opening.pins[0],
                "--target",
                SINCE,
                data=request,
                fail=True,
            )
        self.assertEqual(desk.read().pin, END.pin)
