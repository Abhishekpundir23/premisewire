"""Run collector, receiver and offline reconstruction as separate processes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.observer import build_feed

ROOT = Path(__file__).resolve().parents[1]
OPEN = "ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775"
TARGET = "3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377"


class DeltaCommands(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.db = folder / "authority.db"
        self.ack = folder / "receiver.json"
        self.base = folder / "cached feed"
        self.full = folder / "full.json"
        a, b = (
            json.loads((ROOT / f"examples/rerun/{name}.json").read_bytes())
            for name in ("before", "after")
        )
        self.base.write_text(canonical(build_feed(case_id="parcel", samples=[a])) + "\n")
        self.full.write_text(canonical(build_feed(case_id="parcel", samples=[a, b])) + "\n")
        self.ack.write_text(
            canonical(dict(case="parcel", revision=1, digest=OPEN, fingerprint=a["fingerprint"]))
        )
        self.opts = ("--case", "parcel", "--expected", TARGET, "--base", self.base)
        self.send = ("observer", "delta", self.full, "--case", "parcel", "--since", self.ack)

    def run_tool(self, *args, data="", code=0):
        proc = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            cwd=ROOT,
            timeout=20,
            capture_output=True,
            text=True,
            input=data,
        )
        self.assertEqual(proc.returncode, code, proc.stderr)
        if code:
            self.assertEqual(proc.stdout, "")
            self.assertNotIn("Traceback", proc.stderr)
            self.assertTrue(proc.stderr)
            return proc.stderr
        self.assertEqual(proc.stderr, "")
        self.assertEqual(proc.stdout, canonical(json.loads(proc.stdout)) + "\n")
        return proc.stdout

    def test_incremental_delivery_and_exact_restoration(self):
        self.run_tool("tracked", "init", self.db)
        self.run_tool(
            "observer", "apply", self.db, self.base, "--case", "parcel", "--expected", OPEN
        )
        ack = self.run_tool("observer", "head", self.db, "--case", "parcel")
        self.assertEqual(ack.strip(), self.ack.read_text())
        self.ack.write_text(ack)
        packet = self.run_tool(*self.send)
        self.assertLess(len(packet), self.full.stat().st_size)
        self.assertEqual(
            self.run_tool("observer", "restore", "-", *self.opts, data=packet),
            self.full.read_text(),
        )
        for status in ["advanced", "duplicate"]:
            result = json.loads(
                self.run_tool("observer", "apply-delta", self.db, "-", *self.opts, data=packet)
            )
            self.assertEqual(result["outcome"], status)
            self.assertEqual(result["digest"], TARGET)

    def test_empty_receiver_requests_full_transfer_and_invalid_input_does_not(self):
        packet = self.run_tool(*self.send)
        self.run_tool("tracked", "init", self.db)
        args = ("observer", "apply-delta", self.db, "-", *self.opts)
        self.assertIn("request the full feed", self.run_tool(*args, data=packet, code=3))
        self.run_tool(*args, data=packet.replace(TARGET, OPEN), code=2)
        self.run_tool("observer", "head", self.db, "--case", "parcel", code=2)
        self.run_tool(
            "observer", "apply", self.db, self.full, "--case", "parcel", "--expected", TARGET
        )
        self.assertEqual(json.loads(self.run_tool(*args, data=packet))["outcome"], "duplicate")

    def test_cannot_replace_a_pin_or_read_two_inputs_from_one_stream(self):
        self.run_tool(*self.send, "--since", self.ack, code=2)
        self.run_tool("observer", "delta", "-", "--case", "parcel", "--since", "-", code=2)
        self.run_tool(
            "observer", "delta", self.full, "--case", "other", "--since", self.ack, code=2
        )
        self.run_tool("observer", "restore", "-", *self.opts[:-1], "-", code=2)
        self.run_tool("observer", "restore", "-", *self.opts, "--expected", OPEN, code=2)
        self.run_tool(
            "observer", "apply-delta", self.db, "-", *self.opts, "--base", self.base, code=2
        )
        self.assertFalse(self.db.exists())
