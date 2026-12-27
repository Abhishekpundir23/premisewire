"""The demo distinguishes admission, durable receipts and stale delivery."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_receiver_demo import main, review


class ReceiverDemoTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "review.sqlite"

    def test_busy_caller_and_lost_receipt_have_different_retry_results(self):
        with redirect_stdout(StringIO()) as out:
            review(self.path, "retry")
        self.assertIn("Receiver full. Cedar kept its packet.", out.getvalue())
        self.assertIn("Atlas    duplicate    entry 1", out.getvalue())
        self.assertIn("Cedar    recorded    entry 3", out.getvalue())
        self.assertEqual(
            pw.CorrectionQueue(self.path).entries(),
            [
                dict(sequence=i, conversation=name, stage="expanded", selection="qa:4")
                for i, name in enumerate(("map-a", "map-b", "map-c"), 1)
            ],
        )

    def test_renewed_grant_blocks_only_the_waiting_action(self):
        with redirect_stdout(StringIO()), self.assertRaises(pw.WireError):
            review(self.path, "renewed")
        queue = pw.CorrectionQueue(self.path)
        self.assertEqual([r["conversation"] for r in queue.entries()], ["map-a"])
        for name in ("map-b", "map-c"):
            self.assertEqual(queue.status(name), dict(stage="expanded", sequence=None))

    def test_stale_delivery_exits_without_a_receipt(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["--scenario", "renewed"]), 2)
        self.assertIn("changed while waiting", out.getvalue())
        self.assertNotIn("entry", out.getvalue())
        self.assertIn("Withhold its receipt", err.getvalue())
