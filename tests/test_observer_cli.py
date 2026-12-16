"""Exercise the collector and the operator as separate CLI processes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire.protocol import canonical

ROOT = Path(__file__).resolve().parents[1]
A, B = (ROOT / f"examples/rerun/{side}.json" for side in ("before", "after"))
AUTHORIZED = "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377"


class ObserverCommands(unittest.TestCase):
    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / "test db"
        self.apply = (
            "observer",
            "apply",
            self.db,
            "-",
            "--case",
            "parcel",
            "--expected",
            AUTHORIZED,
        )

    def call(self, *args, stdin=b"", code=0):
        proc = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            cwd=ROOT,
            capture_output=True,
            input=stdin,
            timeout=20,
        )
        self.assertEqual(proc.returncode, code, proc.stderr)
        if code:
            self.assertEqual(proc.stdout, b"")
            self.assertTrue(proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            return
        self.assertEqual(proc.stderr, b"")
        result = json.loads(proc.stdout)
        self.assertEqual((canonical(result) + "\n").encode(), proc.stdout)
        return result

    def test_local_capture_files_and_streamed_delivery(self):
        feed = self.call("observer", "build", "--case", "parcel", A, A, B)
        self.assertEqual(feed["digest"], AUTHORIZED)
        self.call("tracked", "init", self.db)
        wire = canonical(feed).encode()
        saved = self.call(*self.apply, stdin=wire)
        self.assertEqual(saved.pop("outcome"), "advanced")
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(self.call(*self.apply, stdin=wire + b"\n")["outcome"], "duplicate")
        self.assertEqual(self.call("observer", "head", self.db, "--case", "parcel"), saved)
        self.assertEqual(
            self.call("tracked", "head", self.db, "--case", "parcel")["fingerprint"],
            saved["fingerprint"],
        )

    def test_null_is_explicit_and_damaged_files_are_errors(self):
        outage = self.call("observer", "build", A, "-", "--case", "parcel", stdin=b"null")
        self.assertIsNone(outage["samples"][-1])
        for value in [b"", b"{}", b"{", b"unavailable"]:
            self.call("observer", "build", A, "-", "--case", "parcel", stdin=value, code=2)
        self.call("observer", "build", A, "-", "-", "--case", "parcel", code=2)

    def test_required_pin_and_repeated_options(self):
        self.call(*self.apply[:-2], code=2)
        self.call(*self.apply, "--expected", "a" * 64, code=2)
        self.call(*self.apply, "--case", "other", code=2)
        self.assertFalse(self.db.exists())
