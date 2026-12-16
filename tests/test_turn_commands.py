"""Each invocation starts a fresh process. Only a question and reply leave the host."""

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
BASE, HEAD = (json.loads(f.read_bytes())["fingerprint"] for f in (A, B))


class TurnCommands(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.db = root / "turns.sqlite"
        self.head = root / "head"
        self.host = ["--session", "desk", "--turn", "review-x"]
        self.assertEqual(self.cmd("init"), {"created": True})

    def cmd(self, action, *args, code=0, data=b"", ident=None, error=None):
        key = [] if action == "init" else (self.host if ident is None else ident)
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", "turns", action, self.db, *key, *args],
            input=data,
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

    def issue(self, *args, **kwargs):
        return self.cmd(
            "issue",
            "--mode",
            "focused",
            "--anchor",
            "status",
            "--grant",
            "both",
            "--case",
            "parcel",
            "--baseline",
            BASE,
            "--observed",
            HEAD,
            "--ttl-seconds",
            "300",
            *args,
            **kwargs,
        )

    def finish(self, wire, *args, before=A, **kwargs):
        return self.cmd(
            "finish",
            "-",
            before,
            B,
            "--confirmed",
            "receipt",
            "--observe",
            self.head,
            *args,
            data=wire,
            **kwargs,
        )

    def test_switch_and_lost_ack(self):
        self.head.write_bytes((HEAD + "\n").encode())
        q = self.issue()
        reply = subprocess.check_output(
            [sys.executable, "-m", "premisewire", "scope", "reply", "switch", "-"],
            input=canonical(q).encode(),
            cwd=ROOT,
            timeout=15,
        )
        self.assertEqual(
            self.finish(reply), {"outcome": "answered", "answer": {"receipt_current": False}}
        )
        self.assertEqual(self.cmd("status")["state"], "answered")
        self.head.unlink()
        self.finish(reply, before="missing", code=2, error="consumed")
        self.assertEqual(self.cmd("close", "cancelled", code=1), {"state": "answered"})

    def test_restrict_never_opens_missing_evidence(self):
        wire = canonical(clarification_reply(self.issue(), "switch")).encode()
        self.assertEqual(self.cmd("restrict", "--grant", "status"), {"state": "pending"})
        self.cmd("restrict", "--grant", "both", code=2, error="cannot add")
        self.assertEqual(
            self.finish(wire, before="missing", code=1), {"outcome": "denied", "answer": None}
        )

    def test_correction_and_stop(self):
        self.issue()
        next_id = [*self.host[:-1], "review-y"]
        self.issue("--replaces", "review-x", ident=next_id)
        self.assertEqual(self.cmd("status")["successor"], "review-y")
        self.assertEqual(self.cmd("close", "cancelled", ident=next_id), {"state": "cancelled"})
        self.finish(b"", ident=next_id, code=2, error="consumed")
        self.assertEqual(self.cmd("status", ident=next_id)["state"], "cancelled")

    def test_invalid_options_and_oversized_attempt(self):
        self.cmd("init", code=2, error="new turn database")
        self.issue("--grant", "both", code=2, error="only once")
        self.issue()
        self.finish(b"", "--confirmed", "status", code=2, error="only once")
        self.finish(b"", before="-", code=2, error="only the reply")
        self.assertEqual(self.cmd("status")["state"], "pending")
        self.finish(b"x" * 513, code=2, error="512")
        self.assertEqual(self.cmd("status")["state"], "failed")

    def test_external_freshness_controls_delivery(self):
        for value, outcome in [(BASE, "superseded"), ("unavailable", "unavailable")]:
            key = [*self.host[:-1], outcome]
            wire = canonical(clarification_reply(self.issue(ident=key), "switch")).encode()
            self.head.write_text(value)
            self.assertEqual(
                self.finish(wire, ident=key, code=1), {"outcome": outcome, "answer": None}
            )
            self.assertEqual(self.cmd("status", ident=key)["state"], outcome)
