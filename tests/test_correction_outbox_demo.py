"""Check the restart and revocation examples against both durable stores."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_outbox_demo import main, review


class OutboxDemoTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def deliveries(self):
        with pw.CorrectionOutbox(self.folder / "outbox.sqlite", lambda *_: False) as box:
            return box.items()

    def test_restart_recovers_the_original_entry_and_clears_the_outbox(self):
        with redirect_stdout(StringIO()) as out:
            review(self.folder, "retry")
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "Atlas is in service. Birch saved its reply in the outbox.",
                "Reviewer busy. Birch will retry.",
                "Birch missed its receipt. Reopening the outbox.",
                "Birch    uncertain",
                "Birch    duplicate    entry 2",
                "Outstanding replies    0",
            ],
        )
        self.assertEqual(self.deliveries(), ())
        self.assertEqual(
            pw.CorrectionQueue(self.folder / "review.sqlite").entries(),
            [
                dict(sequence=i, conversation=name, stage="expanded", selection="qa:4")
                for i, name in enumerate(("atlas", "birch"), 1)
            ],
        )

    def test_denied_reply_stays_on_hold(self):
        with redirect_stdout(StringIO()), self.assertRaises(pw.WireError):
            review(self.folder, "revoked")
        self.assertEqual(
            self.deliveries(),
            (pw.CorrectionDelivery(caller="birch", action="pick", status="denied"),),
        )
        queue = pw.CorrectionQueue(self.folder / "review.sqlite")
        self.assertEqual([e["conversation"] for e in queue.entries()], ["atlas"])
        self.assertEqual(queue.status("birch"), dict(stage="expanded", sequence=None))

    def test_revocation_stops_the_cli_without_a_receipt(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["--scenario", "revoked"]), 2)
        self.assertIn("Permission revoked while Birch waited.", out.getvalue())
        self.assertTrue(out.getvalue().endswith("Birch    denied\n"))
        self.assertNotIn("entry", out.getvalue())
        self.assertEqual(err.getvalue(), "Delivery stopped. No receipt for Birch.\n")
