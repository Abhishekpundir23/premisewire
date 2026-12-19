"""Exercise an actual interrupted receiver and independently inspect recovery."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.catchup import recovery
from premisewire.protocol import decode


class CatchUpRecovery(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_atomic_recovery_before_and_after_a_batch_commit(self):
        run = subprocess.run
        exits = []
        deliveries = []
        observed = []
        dirs = set()

        def record(command, **kwargs):
            body = decode(kwargs["input"])
            if command[0] == "node":
                for offer in body["offers"]:
                    self.assertEqual(set(offer), {"approval", "feed"})
                self.assertEqual(
                    [len(o["feed"]["samples"]) for o in body["offers"]], [1, 3, 4, 4, 4]
                )
                return run(command, **kwargs)
            root = Path(kwargs["cwd"])
            dirs.add(root)
            path = root / "desk.db"
            before = decode(recovery._row(path)[2])["epoch"]
            self.assertEqual(len(bytes.fromhex(body["stamps"])), 3 * 32)
            history = body["host"]["history"]
            deliveries.append([item["revision"] for item in history])
            self.assertTrue(all("grant" not in item for item in history))
            child = run(command, **kwargs)
            self.assertEqual(child.stdout, b"")
            exits.append(child.returncode)
            observed.append((before, decode(recovery._row(path)[2])["epoch"]))
            return child

        with patch.object(recovery.subprocess, "run", new=record):
            result = recovery.replay()
        self.assertEqual(exits, [71, 72, 71, 72])
        self.assertEqual(deliveries, [[3, 4], [3, 4], [4, 4], [4, 4]])
        self.assertEqual(observed, [(1, 1), (1, 4), (2, 2), (2, 5)])
        self.assertEqual(len(dirs), 4)
        self.assertFalse(any(path.exists() for path in dirs))
        self.assertEqual(result["node_stamps"], 5)
        for field in ("process_exits", "recovery_denials", "stale_rejections"):
            self.assertEqual(result[field], 4)
        first, second = result["windows"]
        self.assertEqual(first["remaining"], ["review", "citation", "recovery"])
        self.assertEqual(second["remaining"], ["review", "recovery"])
        for window, current, changes in ((first, "supported", 3), (second, "conflict", 4)):
            self.assertEqual(window["end"] - window["start"], 3)
            self.assertEqual(window["retries"], ["advanced", "duplicate"])
            self.assertEqual(window["updates"], changes)
            self.assertEqual(
                window["release"],
                dict(
                    goal="release.approved",
                    baseline="supported",
                    current=current,
                    observed=["refuted", "conflict", "supported"],
                ),
            )

    def test_clean_exit_or_early_output_is_not_recovery(self):
        delivery = recovery.batch(next(recovery.histories()).steps)
        for code, stdout in ((0, b""), (71, b"leak"), (72, b"")):
            fake = subprocess.CompletedProcess([], code, stdout=stdout)
            with (
                TemporaryDirectory() as tmp,
                patch.object(recovery.subprocess, "run", return_value=fake),
                self.assertRaisesRegex(RuntimeError, "commit boundary"),
            ):
                recovery._interrupt(Path(tmp), delivery, "before")

    def test_invalid_peer_cannot_substitute_receiver_stamps(self):
        with (
            patch.object(recovery, "node_stamps", return_value=[bytes(32)] * 5),
            self.assertRaisesRegex(ValueError, "stamps differ"),
        ):
            recovery.replay()
