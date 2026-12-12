"""Recovery checks across real process exits and a pre-delivery database."""

import os
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import Replica, parse

_POLICY, _ = parse("wire 1 process\nsource ci x")
# Run a receiver in a separate interpreter. Interrupt immediately after its
# first INSERT or immediately after receive_ack commits but before any reply.
_RECEIVER = r"""
import os
import sys
from premisewire import Replica, parse

policy, _ = parse("wire 1 process\nsource ci x")
db = Replica(sys.argv[1], policy)
if sys.argv[2] == "during":
    def interrupt(conn, events):
        Replica._save(conn, list(events)[:1])
        os._exit(71)
    db._save = interrupt
ack = db.receive_ack(sys.stdin.buffer.read(), writers={"ci"})
if sys.argv[2] == "after":
    os._exit(72)
sys.stdout.buffer.write(ack)
"""


class DeliveryProcessTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "source.db"
        self.target = Path(temp.name) / "target.db"

    def receive_in_process(self, data, stage, exit_code):
        completed = subprocess.run(
            [sys.executable, "-c", _RECEIVER, os.fspath(self.target), stage],
            input=data,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(completed.returncode, exit_code, completed.stderr)
        if exit_code:
            self.assertEqual(completed.stdout, b"")
        return completed.stdout

    def test_exit_during_write_and_after_commit(self):
        sender = Replica(self.source, _POLICY)
        sender.record("ci", "assert", "x", "Original")
        sender.record("ci", "retract", "ci:1", "Stale")
        sender.record("ci", "assert", "!x", "Correction")
        frame = sender.prepare("review")
        self.receive_in_process(frame, "during", 71)
        self.assertEqual(Replica(self.target, _POLICY).snapshot(), ())
        self.assertEqual(Replica(self.source, _POLICY).prepare("review"), frame)
        self.receive_in_process(frame, "after", 72)
        self.assertEqual(Replica(self.target, _POLICY).snapshot(), sender.snapshot())
        retry = Replica(self.source, _POLICY).prepare("review")
        ack = self.receive_in_process(retry, "normal", 0)
        self.assertTrue(sender.confirm("review", ack))
        self.assertIsNone(sender.prepare("review"))
        self.assertEqual(Replica(self.target, _POLICY).snapshot(), sender.snapshot())

    def test_additive_upgrade_retains_observations(self):
        original = Replica(self.source, _POLICY)
        original.record("ci", "assert", "x", "Existing observation")
        before = original.snapshot()
        # Reproduce the exact two-table schema from the previous version.
        with closing(sqlite3.connect(self.source)) as connection, connection:
            connection.execute("DROP TABLE pw_delivery")
        migrated = Replica(self.source, _POLICY)
        self.assertEqual(migrated.snapshot(), before)
        ack = self.receive_in_process(migrated.prepare("review"), "normal", 0)
        self.assertTrue(migrated.confirm("review", ack))
        self.assertEqual(Replica(self.target, _POLICY).snapshot(), before)
