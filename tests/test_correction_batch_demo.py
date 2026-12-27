"""Check that the shared save survives restart and each caller still needs permission."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import premisewire as pw
from examples.correction_batch_demo import main, review


class BatchDemoTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def check_saved(self, *choices):
        queue = pw.CorrectionQueue(self.folder / "review.sqlite")
        self.assertEqual(
            queue.entries(),
            [
                dict(sequence=i, conversation=name, stage="expanded", selection=choice)
                for i, (name, choice) in enumerate(choices, 1)
            ],
        )
        with pw.CorrectionOutbox(self.folder / "outbox.sqlite", lambda *_: False) as box:
            return box.items()

    def test_restart_checks_the_original_group_without_saving_it_again(self):
        with (
            redirect_stdout(StringIO()) as out,
            patch.object(pw, "enqueue_corrections", wraps=pw.enqueue_corrections) as save,
            patch.object(pw, "retained_corrections", wraps=pw.retained_corrections) as lookup,
        ):
            self.assertEqual(review(self.folder, "restart"), ())
        save.assert_called_once()
        lookup.assert_called_once()
        self.assertEqual(save.call_args.args[1], lookup.call_args.args[1])
        self.assertEqual(self.check_saved(("atlas", "qa:4"), ("birch", "qa:5")), ())
        self.assertIn("Atlas    recorded    entry 1\nBirch    recorded    entry 2", out.getvalue())

    def test_revocation_holds_only_birch_after_the_group_save(self):
        with redirect_stdout(StringIO()):
            held = review(self.folder, "revoked")
        self.assertEqual(held, (pw.CorrectionDelivery("birch", "pick", "denied"),))
        self.assertEqual(self.check_saved(("atlas", "qa:4")), held)

    def test_cli_marks_a_partial_delivery_for_review(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["--scenario", "revoked"]), 2)
        self.assertIn("Birch lost permission before delivery.", out.getvalue())
        self.assertIn("Atlas    recorded    entry 1\nBirch    denied", out.getvalue())
        self.assertTrue(out.getvalue().endswith("Outstanding replies    1\n"))
        self.assertEqual(err.getvalue(), "Birch needs review.\n")
