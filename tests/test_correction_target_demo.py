"""A structurally valid chat proposal can still select the wrong result."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples import correction_target_demo as demo
from premisewire import WireError

WITHHELD = (2, "", "No verified proposal to display.\n")


class CorrectionTargetDemo(unittest.TestCase):
    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_replacement_remains_a_question(self):
        code, out, err = self.call()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("qa:4 is an active QA assertion.", out)
        self.assertIn("Did you mean the Linux result?", out)
        self.assertNotIn("mismatch", out)
        self.assertTrue(out.endswith("No records changed.\n"))

    def test_active_but_wrong_proposal_passes_the_check(self):
        code, out, err = self.call("--proposal", "qa:2")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("qa:2 is an active QA assertion.", out)
        self.assertIn("Did you mean the Windows result?", out)
        self.assertIn("Example mismatch. QA meant Linux.", out)

    def test_clarification_has_no_selection(self):
        code, out, err = self.call("--clarify")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Which result do you mean?", out)
        self.assertNotIn("qa:", out)

    def test_retired_retraction_foreign_absent_and_malformed_choices(self):
        for choice in ("qa:1", "qa:3", "release:1", "qa:5", "private detail", ""):
            with self.subTest(choice=choice):
                self.assertEqual(self.call("--proposal", choice), WITHHELD)

    def test_renewal_and_withdrawal_invalidate_even_an_unrelated_selection(self):
        for scenario in ("renewed", "withdrawn"):
            for args in ((), ("--proposal", "qa:2"), ("--clarify",)):
                with self.subTest(scenario=scenario, args=args):
                    self.assertEqual(self.call("--scenario", scenario, *args), WITHHELD)

    def test_verification_failure_hides_the_chat_and_error(self):
        with patch.object(demo, "verify_correction_target", side_effect=WireError("private")):
            self.assertEqual(self.call(), WITHHELD)
