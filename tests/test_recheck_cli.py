"""Check process boundaries and operator behavior on the installed package."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import demo_plan


class RecheckCLI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        cases = {row["id"]: row for row in demo_plan()["cases"]}
        first = cases["run-02-1"]
        self.samples = [first["before"], first["after"], cases["run-02-2"]["after"]]
        self.feed = build_feed(case_id="parcel", samples=self.samples)
        prefix = build_feed(case_id="parcel", samples=self.samples[:2])
        self.head = self.root / "opening.json"
        self.head.write_text(
            canonical(
                dict(
                    case="parcel",
                    revision=2,
                    digest=prefix["digest"],
                    fingerprint=self.samples[1]["fingerprint"],
                )
            )
            + "\n"
        )
        self.file = self.root / "new evidence"
        self.file.write_text(canonical(self.feed) + "\n")
        self.args = [
            "--case",
            "parcel",
            "--opening",
            self.head,
            "--expected",
            self.feed["digest"],
            "--baseline",
            self.samples[0]["fingerprint"],
        ]

    def call(self, *args, code=0, data=""):
        p = subprocess.run(
            [sys.executable, "-m", "premisewire", "observer", "recheck", *args],
            capture_output=True,
            text=True,
            input=data,
            timeout=18,
        )
        self.assertEqual(p.returncode, code, p.stderr)
        if code == 2:
            self.assertNotIn("Traceback", p.stderr)
            self.assertTrue(p.stderr)
            self.assertEqual(p.stdout, "")
            return
        self.assertFalse(p.stderr)
        result = json.loads(p.stdout)
        self.assertEqual(p.stdout, canonical(result) + "\n")
        self.assertEqual(set(result), {"action", "reason", "changed"})
        return result

    def test_raw_values_do_not_leave_the_comparison(self):
        for select, code in [("status", 0), ("receipt", 1), ("both", 1)]:
            result = self.call(
                self.file,
                *self.args,
                "--select",
                select,
                "--grant",
                select,
                "--confirmed",
                select,
                code=code,
            )
            if code:
                self.assertEqual(
                    result, dict(action="ask", reason="changed", changed=["receipt_current"])
                )
            else:
                self.assertEqual(result, dict(action="retain", reason="unchanged", changed=[]))
        self.assertEqual({p.name for p in self.root.iterdir()}, {"new evidence", "opening.json"})

    def test_unauthorized_reads_do_not_even_open_the_feed_path(self):
        for grant, confirmation, action, reason in [
            ("both", "missing", "ask", "unconfirmed"),
            ("both", "status", "ask", "mismatch"),
            ("status", "both", "deny", "denied"),
            ("none", "missing", "deny", "denied"),
        ]:
            outcome = self.call(
                self.root / "absent",
                *self.args,
                "--select",
                "both",
                "--grant",
                grant,
                "--confirmed",
                confirmation,
                code=1,
            )
            self.assertEqual(outcome, dict(action=action, reason=reason, changed=[]))

    def test_valid_stdin_but_ambiguous_or_incomplete_authority_fails(self):
        opts = [*self.args, "--select", "status", "--grant", "status", "--confirmed", "status"]
        self.assertEqual(self.call("-", *opts, data=canonical(self.feed))["action"], "retain")
        stdin_head = ["--case", "parcel", "--opening", "-", *opts[4:]]
        self.assertEqual(
            self.call(self.file, *stdin_head, data=self.head.read_text())["action"], "retain"
        )
        self.call("-", *stdin_head, code=2)
        self.call(self.file, *opts[:-2], code=2)
        self.call(self.file, *opts[:6], *opts[8:], code=2)
        self.call(self.file, *opts[:7], self.samples[2]["fingerprint"], *opts[8:], code=2)
        for repeat in [
            "--grant",
            "--select",
            "--confirmed",
            "--expected",
            "--case",
            "--opening",
            "--baseline",
        ]:
            self.call(self.file, *opts, repeat, opts[opts.index(repeat) + 1], code=2)
        self.call(self.file, *opts[:5], "0" * 64, *opts[6:], code=2)
