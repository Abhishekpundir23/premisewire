"""The fictional retry can find a decision, record the first one or refuse acknowledgement."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

from examples.correction_retry_demo import main


class RetryDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_lost_confirmation_while_another_writer_is_active(self):
        code, out, err = self.run_demo()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("before the reservation was released", out)
        self.assertIn("duplicate for entry 1", out)
        self.assertTrue(out.endswith("after retry    1\n"))

    def test_missing_first_delivery(self):
        code, out, err = self.run_demo("--scenario", "missing")
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("reservation", out)
        self.assertIn("recorded for entry 1", out)
        self.assertTrue(out.endswith("after retry    1\n"))

    def test_permission_renewal_does_not_divulge_a_receipt(self):
        code, out, err = self.run_demo("--scenario", "renewed")
        self.assertEqual(code, 2)
        self.assertIn("No acknowledgement", err)
        self.assertNotIn("entry", out)
        self.assertNotIn("Received", out)
