"""Read back the decisions and any held work in the map release example."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_turns_demo import main, review


class TurnsDemoTests(unittest.TestCase):
    def test_only_separate_exports_can_alternate(self):
        choices = {"east-a": "qa:4", "east-b": "qa:4", "west-a": "qa:5", "west-b": "qa:5"}
        alternate = ["west-a", "east-a", "west-b", "east-b"]
        for limit, linked, order in (
            (0, False, list(choices)),
            (1, False, alternate),
            (1, True, list(choices)),
        ):
            with self.subTest(limit=limit, linked=linked), TemporaryDirectory() as folder:
                root = Path(folder)
                self.assertEqual(review(root, limit=limit, linked=linked), order)
                self.assertEqual(
                    pw.CorrectionQueue(root / "review.sqlite").entries(),
                    [
                        dict(
                            sequence=i, conversation=name, stage="expanded", selection=choices[name]
                        )
                        for i, name in enumerate(order, 1)
                    ],
                )
                with pw.CorrectionOutbox(root / "outbox.sqlite", lambda *_: False) as box:
                    self.assertEqual(box.pending, 0)

    def test_denial_holds_the_rest_of_the_joint_release(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            root = Path(folder)
            with self.assertRaises(pw.WireError):
                review(root, limit=1, linked=True, revoked=True)
            self.assertEqual(pw.CorrectionQueue(root / "review.sqlite").entries(), [])
            with pw.CorrectionOutbox(root / "outbox.sqlite", lambda *_: False) as box:
                self.assertEqual(
                    box.items(),
                    (
                        pw.CorrectionDelivery("qa", "east-a", "denied"),
                        pw.CorrectionDelivery("qa", "east-b", "ready"),
                        pw.CorrectionDelivery("qa", "west-a", "ready"),
                        pw.CorrectionDelivery("qa", "west-b", "ready"),
                    ),
                )

    def test_cli_explains_the_difference_and_flags_a_denied_delivery(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main([]), 0)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("Separate exports    west-a  east-a  west-b  east-b", out.getvalue())
        self.assertIn("Joint release       east-a  east-b  west-a  west-b", out.getvalue())
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["--scenario", "revoked"]), 2)
        self.assertIn("east-a    denied", out.getvalue())
        self.assertNotIn("matched", out.getvalue())
        self.assertIn("Check the outbox", err.getvalue())
