"""Check the installed command over stdin and immutable files."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import digest, investigate, parse

_SOURCE = """wire 1 review
source ci tests.pass
source qa tests.pass
source review approved
rule accept ready <- approved & tests.pass
rule block !ready <- !tests.pass
review:1 + approved "private review"
ci:1 + tests.pass "private result"
qa:1 + !tests.pass "private report"
qa:2 - qa:1 "private correction"
"""


class InvestigateCLITest(unittest.TestCase):
    def cli(self, *args, code=0):
        proc = subprocess.run(
            [sys.executable, "-m", "premisewire", "investigate", *args],
            input=_SOURCE,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertNotIn("private", proc.stdout)
        if code:
            self.assertEqual(proc.stdout, "")
            self.assertIn("premisewire:", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
            return None
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def test_step_before_and_after_correction(self):
        policy, events = parse(_SOURCE)
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "review.pw")
            path.write_text(_SOURCE, encoding="utf-8")
            dispute = self.cli(path, "ready", "--step", "3")
            self.assertEqual(dispute, investigate(policy, events[:3], "ready"))
            self.assertEqual(dispute["snapshot"], digest(policy, events[:3]))
            self.assertTrue(dispute["hypothetical"])
            self.assertEqual(dispute["status"], "unknown")
            question = dispute["question"]
            self.assertEqual(question["atom"], "tests.pass")
            self.assertEqual(question["withdrawals"], ["ci:1", "qa:1"])
            self.assertEqual(question["outcomes"]["refuted"], "refuted")
            after = self.cli(path, "ready")
            self.assertIsNone(after["question"])
            self.assertTrue(after["stable"])
            self.assertEqual(after["status"], "supported")
            self.assertEqual(path.read_text(encoding="utf-8"), _SOURCE)

    def test_unavailable_flags_accumulate_over_stdin(self):
        args = ["-", "ready", "--step", "0", "--unavailable", "approved"]
        self.assertEqual(self.cli(*args)["question"]["atom"], "tests.pass")
        closed = self.cli(*args, "--unavailable", "tests.pass")
        self.assertIsNone(closed["question"])
        self.assertTrue(closed["stable"])
        self.assertEqual(closed["status"], "unknown")

    def test_invalid_requests_have_diagnostics_only(self):
        self.cli("-", "!ready", code=2)
        self.cli("-", "ready", "--step", "5", code=2)
        self.cli("-", "ready", "--unavailable", "ready", code=2)
        self.cli("-", "ready", "--unavailable", "approved", "--unavailable", "approved", code=2)

    def test_cli_keeps_all_support_ids(self):
        doc = _SOURCE.split("qa:2")[0]
        doc += "".join(f'ci:{i} + tests.pass "private repeat"\n' for i in range(2, 20))
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "many.pw")
            path.write_text(doc, encoding="utf-8")
            question = self.cli(path, "ready")["question"]
        self.assertEqual(len(question["positive"]), 19)
        self.assertEqual(question["negative"], ["qa:1"])
