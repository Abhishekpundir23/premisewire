"""Checkpoint handoffs must be lossless and fail without partial stdout."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_batch_demo import fixtures
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.recheck import review_updates


class UpdateCLI(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.target, notes = fixtures(4)
        self.notes = [dict(note, instance="v1", seen=None) for note in notes]
        self.feed = root / "feed %.json"
        self.path = root / "notes #.json"
        self.feed.write_text(canonical(self.target) + "\n")

    def run_command(self, *args, code, data=""):
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "review-updates",
                "--case",
                "desk",
                "--expected",
                self.target["digest"],
                *args,
            ],
            input=data,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(run.returncode, code, (run.stderr, run.stdout))
        if code == 2:
            self.assertEqual(run.stdout, "")
            self.assertIn("premisewire", run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        self.assertFalse(run.stderr)
        rows = decode(run.stdout)
        self.assertEqual(run.stdout, canonical(rows) + "\n")
        return rows

    def test_either_input_on_stdin_and_both_open_and_new_need_attention(self):
        rows = self.run_command(self.feed, "--notes", "-", code=1, data=canonical(self.notes))
        self.assertEqual(
            rows,
            review_updates(
                self.target, case_id="desk", expected=self.target["digest"], notes=self.notes
            ),
        )
        self.assertEqual(rows[0]["attention"], "new")
        for note, row in zip(self.notes, rows, strict=True):
            note["seen"] = row["checkpoint"]
        self.path.write_text(canonical(self.notes))
        replay = self.run_command("-", "--notes", self.path, code=1, data=canonical(self.target))
        self.assertTrue(any(r["attention"] == "open" for r in replay))
        self.assertFalse(any(r["attention"] == "new" for r in replay))
        clear = [n for n, r in zip(self.notes, replay, strict=True) if r["attention"] == "clear"]
        self.assertTrue(clear)
        self.path.write_text(canonical(clear))
        self.assertTrue(
            all(
                r["action"] == "retain"
                for r in self.run_command(self.feed, "--notes", self.path, code=0)
            )
        )

    def test_withheld_queues_never_attempt_file_io_for_evidence(self):
        missing = self.path.with_name("missing")
        denied = [n | dict(grant="none") for n in self.notes]
        first = self.run_command(missing, "--notes", "-", code=1, data=canonical(denied))
        self.assertTrue(
            all(r["attention"] == "new" and r["checkpoint"]["digest"] is None for r in first)
        )
        for n, r in zip(denied, first, strict=True):
            n["seen"] = r["checkpoint"]
        replay = self.run_command(missing, "--notes", "-", code=1, data=canonical(denied))
        self.assertTrue(all(r["attention"] == "open" and not r["changed"] for r in replay))

    def test_bad_last_display_and_rollback_write_nothing(self):
        later, _ = fixtures(5)
        last = self.notes[3]
        (seen,) = review_updates(later, case_id="desk", expected=later["digest"], notes=[last])
        queue = self.notes[:3] + [last | dict(seen=seen["checkpoint"])]
        error = self.run_command(self.feed, "--notes", "-", code=2, data=canonical(queue))
        self.assertIn("handoff", error)
        self.assertIn("prefix", error)
        queue[-1]["instance"] = "replacement"
        error = self.run_command(self.feed, "--notes", "-", code=2, data=canonical(queue))
        self.assertIn("checkpoint", error)

    def test_strict_cli_and_input_contract(self):
        self.run_command("-", "--notes", "-", code=2)
        self.run_command(self.feed, code=2)
        self.run_command(self.feed, "--notes", self.path, "--notes", "-", code=2)
        self.run_command(self.feed, "--notes", "-", "--case", "desk", code=2)
        for invalid in [
            "[]",
            "null",
            "[1.0]",
            '[{"seen":null,"seen":null}]',
            canonical(fixtures(4)[1]),
        ]:
            self.run_command(self.feed, "--notes", "-", code=2, data=invalid)
