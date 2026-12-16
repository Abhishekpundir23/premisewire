"""The operator can see a later publication without rewriting an earlier outcome."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import canonical
from premisewire.clarify import clarification_reply

ROOT = Path(__file__).resolve().parents[1]
A, B = [ROOT / f"examples/rerun/{side}.json" for side in ("before", "after")]
BASE, HEAD = [json.loads(p.read_bytes())["fingerprint"] for p in (A, B)]
KEY = ["--session", "desk", "--turn", "a"]


class TrackedCommands(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.db = root / "store.sqlite"
        self.current = root / "current"
        self.cmd("init")
        self.head = self.cmd(
            "publish", "--case", "parcel", "--revision", "1", "--fingerprint", HEAD
        )

    def cmd(self, action, *args, wire=None, code=0, error=None, tool="tracked"):
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", tool, action, self.db, *args],
            input=None if wire is None else canonical(wire).encode(),
            capture_output=True,
            cwd=ROOT,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        if code == 2:
            self.assertEqual(result.stdout, b"")
            self.assertIn(error, result.stderr.decode())
            self.assertNotIn(b"Traceback", result.stderr)
            return
        self.assertEqual(result.stderr, b"")
        record = json.loads(result.stdout)
        self.assertEqual(result.stdout, (canonical(record) + "\n").encode())
        return record

    def reply(self, *args, **kwargs):
        q = self.cmd(
            "issue",
            *KEY,
            "--case",
            "parcel",
            "--anchor",
            "receipt",
            "--mode",
            "direct",
            "--baseline",
            BASE,
            "--observed",
            HEAD,
            "--grant",
            "receipt",
            "--ttl-seconds",
            "300",
            *args,
            **kwargs,
        )
        if q:
            self.assertNotIn("revision", q)
            return clarification_reply(q, "receipt")

    def test_accepted_answer_then_later_outage(self):
        self.assertEqual(self.head, dict(case="parcel", revision=1, fingerprint=HEAD))
        wire = self.reply("--revision", "1")
        self.current.write_bytes((HEAD + "\n").encode())
        record = self.cmd(
            "finish",
            *KEY,
            "-",
            A,
            B,
            "--confirmed",
            "receipt",
            "--observe",
            self.current,
            wire=wire,
        )
        self.assertEqual(record, dict(outcome="answered", answer=dict(receipt_current=False)))
        initial = self.cmd("status", *KEY)
        self.assertEqual(initial["publication"], "matched")
        self.assertEqual(initial["revision"], initial["published_revision"])
        second = self.cmd("publish", "--case", "parcel", "--revision", "3", "--unavailable")
        self.assertEqual(second, dict(case="parcel", revision=3, fingerprint=None))
        self.assertEqual(self.cmd("head", "--case", "parcel"), second)
        self.assertEqual(
            self.cmd("status", *KEY),
            initial | dict(publication="unavailable", published_revision=3),
        )
        self.assertEqual(initial["state"], "answered")
        self.assertNotIn("answer", initial)

    def test_superseded_before_claim_does_not_open_capture_files(self):
        wire = self.reply("--revision", "1")
        self.cmd("publish", "--case", "parcel", "--revision", "2", "--fingerprint", HEAD)
        record = self.cmd(
            "finish",
            *KEY,
            "-",
            "missing",
            "missing",
            "--confirmed",
            "receipt",
            "--observe",
            self.current,
            wire=wire,
            code=1,
        )
        self.assertEqual(record, dict(outcome="superseded", answer=None))
        status = self.cmd("status", *KEY)
        self.assertEqual(
            (status["state"], status["revision"], status["published_revision"]),
            ("superseded", 1, 2),
        )

    def test_mixed_versions_and_ambiguous_inputs_fail_closed(self):
        self.reply(code=2, error="--revision")
        self.reply("--revision", "2", code=2, error="published revision")
        self.cmd(
            "publish",
            "--case",
            "parcel",
            "--revision",
            "2",
            "--revision",
            "3",
            "--unavailable",
            code=2,
            error="only once",
        )
        self.cmd(
            "publish",
            "--case",
            "parcel",
            "--revision",
            "2",
            "--unavailable",
            "--fingerprint",
            BASE,
            code=2,
            error="--fingerprint",
        )
        self.cmd(
            "publish",
            "--case",
            "parcel",
            "--revision",
            "1",
            "--unavailable",
            code=2,
            error="conflicting",
        )
        self.assertEqual(self.cmd("head", "--case", "parcel"), self.head)
        self.reply("--revision", "1")
        self.cmd("close", *KEY, "cancelled", tool="turns", code=2, error="v1")
        self.assertEqual(self.cmd("status", *KEY)["state"], "pending")
        self.assertEqual(self.cmd("close", *KEY, "cancelled"), dict(state="cancelled"))
