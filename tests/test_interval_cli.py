"""CLI checks the supplied interval and never writes or grants access."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.interval.corpus import cases
from premisewire import canonical


class IntervalCLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = next(r for r in cases() if r.scenario == "recovered1")

    def invoke(self, path, grant="both", expected=None):
        feed = self.history.feed
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "interval",
                "-",
                "--case",
                feed["case"],
                "--opening",
                path,
                "--expected",
                expected or feed["digest"],
                "--grant",
                grant,
            ],
            input=canonical(feed).encode(),
            capture_output=True,
            timeout=20,
        )

    def test_passing_endpoint_with_failure_and_mismatched_digest(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        path = directory / "head.json"
        path.write_text(canonical(self.history.opening))
        proc = self.invoke(path)
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        feed = self.history.feed
        result = dict(
            action="checked",
            case=feed["case"],
            digest=feed["digest"],
            offset=1,
            revision=len(feed["samples"]),
            current="yes",
            continuous="no",
            citation="no",
        )
        self.assertEqual(proc.stdout, (canonical(result) + "\n").encode())
        for proc in (self.invoke(path, expected="0" * 64), self.invoke("-")):
            self.assertEqual((proc.returncode, proc.stdout), (2, b""))
            self.assertNotIn(b"Traceback", proc.stderr)
        self.assertEqual(list(directory.iterdir()), [path])

    def test_denied_without_opening_or_valid_digest(self):
        for grant in ("receipt", "status", "none"):
            proc = self.invoke("missing-head.json", grant=grant, expected="invalid")
            self.assertEqual(
                (proc.returncode, proc.stderr, proc.stdout), (1, b"", b'{"action":"deny"}\n')
            )
