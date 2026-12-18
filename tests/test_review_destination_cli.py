"""Read a single historical value only under a current host selection."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case


class DestinationCommand(unittest.TestCase):
    def case(self, reviewer="mira"):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(root, reviewer)

    def setUp(self):
        self.case()

    def read(self, *selection, code=0):
        args = ["observer", "destination", self.host["feed"]]
        for key in ("database", "case_id", "reviewer", "expected", "pending", "packets"):
            args.extend(["--case" if key == "case_id" else "--" + key, self.host[key]])
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", *args, *selection],
            input=b"",
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
            return
        self.assertFalse(result.stderr)
        return json.loads(result.stdout)

    def test_reviewers_see_different_first_changes_without_confirming(self):
        selection = ("--id", "brief", "--field", "status")
        expected = dict(id="brief", field="status", revision=3, after="supported", now="unverified")
        self.assertEqual(self.read(*selection), expected)
        self.assertEqual(self.read(*selection), expected)
        self.case("jo")
        self.assertEqual(self.read(*selection), expected | dict(revision=2, after="refuted"))

    def test_expiry_keeps_a_boolean_and_omits_the_previous_value(self):
        result = self.read("--id", "audit", "--field", "receipt_current")
        self.assertEqual(
            result,
            dict(id="audit", field="receipt_current", revision=2, after=False, now="unverified"),
        )
        self.assertIs(result["after"], False)

    def test_no_default_or_fallback_for_an_unavailable_field(self):
        for args in [
            "--id brief",
            "--field status",
            "--id brief --field current",
            "--id brief --field status --field status",
            "--id brief --field status --proposal -",
            "--id handoff --field status",
            "--id foreign --field status",
            "--id audit --field status",
        ]:
            with self.subTest(args=args):
                self.read(*args.split(), code=2)

    def test_the_whole_pinned_queue_must_still_be_valid(self):
        for event in ("unavailable", "damage", "publish", "confirm", "revoke"):
            with self.subTest(event=event):
                self.case()
                _change(event, self.host, self.notes)
                self.read("--id", "brief", "--field", "status", code=2)
