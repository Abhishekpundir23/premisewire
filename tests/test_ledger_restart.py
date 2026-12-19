"""Exercise real process interruptions and verify the recovery controls."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.ledger import restart
from premisewire.protocol import decode


class LedgerRestart(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_recover_lost_writes_and_lost_replies(self):
        run = subprocess.run
        exits = []
        directories = set()

        def record(command, **kwargs):
            if command[0] == "node":
                body = decode(kwargs["input"])
                for offer in body["offers"]:
                    self.assertEqual(set(offer), {"approval", "feed"})
                return run(command, **kwargs)
            directory = Path(kwargs["cwd"])
            self.assertTrue((directory / "notes.sqlite3").is_file())
            directories.add(directory)
            proc = run(command, **kwargs)
            self.assertEqual(proc.stdout, b"")
            exits.append(proc.returncode)
            return proc

        with patch.object(restart.subprocess, "run", side_effect=record):
            result = restart.replay()
        self.assertEqual(exits, [71, 72, 71, 72])
        self.assertEqual(len(directories), 1)
        self.assertFalse(directories.pop().exists())
        self.assertEqual(
            result,
            dict(
                node_stamps=5,
                process_exits=4,
                recovery_denials=4,
                stale_rejections=1,
                advance_retries=["advanced", "duplicate"],
                ack_retries=["acknowledged", "duplicate"],
                pending_after_recovery=["review", "citation"],
            ),
        )

    def test_clean_exit_is_not_evidence_of_interruption(self):
        step = next(restart.histories()).steps[1]
        clean = subprocess.CompletedProcess([], 0, stdout=b"")
        with (
            TemporaryDirectory() as tmp,
            patch.object(restart.subprocess, "run", return_value=clean),
            self.assertRaisesRegex(RuntimeError, "commit boundary"),
        ):
            restart._recover(Path(tmp), step, "before")

    def test_unmatched_sender_cannot_fall_back_to_python_stamps(self):
        with (
            patch.object(restart, "node_stamps", return_value=[bytes(32)] * 5),
            self.assertRaisesRegex(ValueError, "different approvals"),
        ):
            restart.replay()
