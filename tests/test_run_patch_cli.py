"""Exercise the collector, offline reviewer and durable observer in separate processes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import build_feed

_ROOT = Path(__file__).resolve().parents[1]
_OPEN = "ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775"
_END = "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377"


class PatchCLI(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.db = root / "release desk.db"
        self.base = root / "prior"
        self.head = root / "ack"
        a, b = [
            json.loads((_ROOT / f"examples/rerun/{name}.json").read_text())
            for name in ("before", "after")
        ]
        self.base.write_text(canonical(build_feed(case_id="parcel", samples=[a])))
        self.head.write_text(
            canonical(dict(case="parcel", revision=1, digest=_OPEN, fingerprint=a["fingerprint"]))
        )
        self.full = canonical(build_feed(case_id="parcel", samples=[a, b]))
        self.opts = ("--base", self.base, "--expected", _END)
        self.patch = self.command("patch", "-", "--since", self.head, data=self.full)

    def command(self, *args, data="", code=0):
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", "observer", *args, "--case", "parcel"],
            cwd=_ROOT,
            input=data,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        self.assertEqual(result.stdout, canonical(json.loads(result.stdout)) + "\n")
        return result.stdout

    def test_cross_process_pipeline_and_partial_rerun(self):
        self.assertEqual(len(self.patch.encode()), 384)
        self.assertEqual(
            self.command("restore-patch", "-", *self.opts, data=self.patch), self.full + "\n"
        )
        report = json.loads(self.command("inspect-patch", "-", *self.opts, data=self.patch))
        self.assertEqual(report["events"][0]["after"], "unknown")
        self.assertEqual(report["events"][0]["before"], "refuted")
        self.assertFalse(self.db.exists())
        subprocess.run(
            [sys.executable, "-m", "premisewire", "tracked", "init", self.db],
            cwd=_ROOT,
            check=True,
            timeout=20,
            capture_output=True,
        )
        self.assertIn(
            "request the full feed",
            self.command("apply-patch", self.db, "-", *self.opts, data=self.patch, code=3),
        )
        self.command("apply", self.db, self.base, "--expected", _OPEN)
        for outcome in ("advanced", "duplicate"):
            result = json.loads(
                self.command("apply-patch", self.db, "-", *self.opts, data=self.patch)
            )
            self.assertEqual(result["outcome"], outcome)
            self.assertEqual(result["digest"], _END)

    def test_no_ambiguous_input_or_implicit_format_conversion(self):
        self.command("patch", "-", "--since", "-", code=2)
        self.command("patch", "-", "--since", self.head, "--since", self.head, code=2)
        self.command("restore-patch", "-", "--base", "-", "--expected", _END, code=2)
        self.command("restore", "-", *self.opts, data=self.patch, code=2)
        for wire in [
            self.patch.replace(_END, _OPEN),
            self.patch.replace("2601", "2600"),
            self.patch.replace('"offset":1', '"offset":1,"offset":1'),
            self.patch.rstrip() + "  ",
        ]:
            self.command("inspect-patch", "-", *self.opts, data=wire, code=2)
