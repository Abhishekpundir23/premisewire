"""The CLI emits exactly one complete result, or no decisions on failure."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import demo_plan


class BatchCLI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.notes = self.root / "trusted notes.json"
        self.path = self.root / "checks.json"
        cases = {row["id"]: row for row in demo_plan()["cases"]}
        a = cases["run-02-1"]["before"]
        b = cases["run-02-2"]["after"]
        initial = build_feed(case_id="desk", samples=[a])
        feed = build_feed(case_id="desk", samples=[a, b])
        self.args = ["--case", "desk", "--expected", feed["digest"]]
        self.path.write_text(canonical(feed) + "\n")
        self.status = dict(
            id="desk-item",
            opening=dict(
                case="desk", revision=1, digest=initial["digest"], fingerprint=a["fingerprint"]
            ),
            baseline=a["fingerprint"],
            select="status",
            confirmed="status",
            grant="status",
        )
        self.proof = self.status | dict(
            id="proof", select="receipt", grant="both", confirmed="receipt"
        )

    def run_batch(self, *args, code, data=""):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "observer", "recheck-batch", *self.args, *args],
            text=True,
            capture_output=True,
            input=data,
            timeout=20,
        )
        self.assertEqual(p.returncode, code, p.stderr)
        if code == 2:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr)
            self.assertNotIn("Traceback", p.stderr)
            return p.stderr
        self.assertFalse(p.stderr)
        decisions = json.loads(p.stdout)
        self.assertEqual(p.stdout, canonical(decisions) + "\n")
        return decisions

    def test_exit_status_order_stdin_and_no_writes(self):
        self.notes.write_text(json.dumps([self.status, self.proof], indent=2))
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        keep = dict(id="desk-item", action="retain", reason="unchanged", changed=[])
        ask = dict(id="proof", action="ask", reason="changed", changed=["receipt_current"])
        self.assertEqual(
            self.run_batch(self.path, "--notes", "-", data=canonical([self.status]), code=0), [keep]
        )
        self.assertEqual(
            self.run_batch("-", "--notes", self.notes, data=self.path.read_text(), code=1),
            [keep, ask],
        )
        self.assertEqual(self.run_batch(self.path, "--notes", self.notes, code=1), [keep, ask])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_only_gated_rows_skip_missing_path(self):
        absent = self.root / "absent"
        held = [self.status | dict(grant="receipt"), self.proof | dict(confirmed=None)]
        rows = self.run_batch(absent, "--notes", "-", data=canonical(held), code=1)
        self.assertEqual([r["action"] for r in rows], ["deny", "ask"])
        self.run_batch(absent, "--notes", "-", data=canonical([held[0], self.proof]), code=2)
        message = self.run_batch(
            absent, "--notes", "-", data=canonical([self.status, self.status]), code=2
        )
        self.assertIn("duplicate", message)
        self.assertNotIn("absent", message)

    def test_late_failure_prints_neither_decisions_nor_fingerprints(self):
        bad = self.proof | dict(baseline="0" * 64)
        msg = self.run_batch(self.path, "--notes", "-", data=canonical([self.status, bad]), code=2)
        self.assertIn("proof", msg)
        self.assertNotIn(bad["baseline"], msg)
        self.assertNotIn(self.status["baseline"], msg)

    def test_no_ambiguous_commands_or_duplicate_note_keys(self):
        self.notes.write_text(canonical([self.status]))
        args = [self.path, "--notes", self.notes]
        self.run_batch("-", "--notes", "-", code=2)
        self.run_batch(*args, "--notes", self.notes, code=2)
        self.run_batch(*args, "--expected", self.args[-1], code=2)
        self.run_batch(*args, "--case", "desk", code=2)
        self.run_batch(self.path, code=2)
        for text in ["[]", "{}", "[null]", '[{"grant":"none",' + canonical(self.status)[1:] + "]"]:
            self.run_batch(self.path, "--notes", "-", data=text, code=2)
