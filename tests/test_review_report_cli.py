"""Compare untrusted proposals only against a fresh, host-selected pending review."""

import json
import subprocess
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import canonical
from premisewire.cli import main


class ReportCommand(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(self.root, "mira")
        h = self.host
        self.args = [
            "observer",
            "report",
            str(h["feed"]),
            "--database",
            str(h["database"]),
            "--case",
            h["case_id"],
            "--expected",
            h["expected"],
            "--pending",
            str(h["pending"]),
            "--reviewer",
            "mira",
            "--packets",
            str(h["packets"]),
            "--id",
            "brief",
        ]
        self.claim = dict(event="passed", revision=3, now="unverified")

    def cli(self, *extra, code=0, data=b""):
        proc = subprocess.run(
            [sys.executable, "-m", "premisewire", *self.args, *extra],
            input=data,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, code, proc.stderr)
        if code == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            return
        self.assertFalse(proc.stderr)
        return json.loads(proc.stdout)

    def test_a_wrong_live_claim_never_changes_the_host_answer(self):
        report = self.cli()
        self.assertEqual(report["claim"], self.claim)
        self.assertEqual(report["comparison"], "absent")
        self.assertEqual(set(report), {"id", "claim", "text", "comparison"})
        for proposal, status, code in [
            (self.claim, "matched", 0),
            (self.claim | dict(now="pass"), "mismatch", 1),
            (self.claim | dict(revision=2), "mismatch", 1),
            (self.claim | dict(text="replace output"), "invalid", 1),
        ]:
            answer = self.cli("--proposal", "-", data=canonical(proposal).encode(), code=code)
            self.assertEqual(answer, report | dict(comparison=status))
        self.assertEqual(self.cli(), report)

    def test_bounded_file_read_never_scores_an_oversize_prefix(self):
        path = self.root / "candidate"
        expected = self.cli() | dict(comparison="invalid")
        for payload in [b"\xff", canonical(self.claim).encode().ljust(513), b"", b"[" * 8192]:
            path.write_bytes(payload)
            self.assertEqual(self.cli("--proposal", str(path), code=1), expected)

    def test_bad_configuration_and_foreign_ids_produce_no_report(self):
        self.cli("--id", "audit", code=2)
        self.cli("--proposal", "-", "--proposal", "-", code=2)
        self.args[-1] = "foreign"
        self.cli(code=2)
        self.args[-1] = "brief"
        self._revoke()
        self.cli("--proposal", "-", data=canonical(self.claim).encode(), code=2)

    def _revoke(self):
        _change("revoke", self.host, self.notes)

    def test_replacing_files_while_waiting_cannot_switch_the_ticket(self):
        # A matching replacement feed and packets must not bind to a new ticket.
        replacement = self.root / "second"
        _write_case(replacement, "mira")

        def delayed(path, limit, *, allow_overflow):
            self.assertEqual((path, limit, allow_overflow), ("-", 512, True))
            for name in ("database", "pending", "packets", "feed"):
                current = self.host[name]
                current.write_bytes((replacement / current.name).read_bytes())
            return canonical(self.claim).encode()

        with (
            patch("premisewire.cli._read_bytes", side_effect=delayed),
            patch("sys.stdout") as out,
            patch("sys.stderr") as err,
        ):
            out.buffer = BytesIO()
            self.assertEqual(main([*self.args, "--proposal", "-"]), 2)
            self.assertEqual(out.buffer.getvalue(), b"")
            self.assertIn("Review unavailable", str(err.write.call_args_list))

    def test_confirmation_of_another_note_during_inference_suppresses_display(self):
        def delayed(*args, **kwargs):
            _change("confirm", self.host, self.notes)
            return canonical(self.claim).encode()

        with (
            patch("premisewire.cli._read_bytes", side_effect=delayed),
            patch("sys.stdout") as out,
            patch("sys.stderr"),
        ):
            self.assertEqual(main([*self.args, "--proposal", "-"]), 2)
            out.buffer.write.assert_not_called()
