"""The example keeps live reports and access separate from the historical edit."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from examples.prepared_correction_demo import main


class PreparedDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        self.assertNotIn("missing tile", out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()

    def test_one_approval_with_missed_delivery_and_new_grant(self):
        code, output, error = self.run_demo()
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(output.count("Current east.pass    supported"), 1)
        self.assertEqual(output.count("Current east.pass    conflict"), 2)
        self.assertIn("previous answer was withheld", output)
        self.assertIn("previous receipt was rejected", output)

    def test_revoked_final_display(self):
        code, output, error = self.run_demo("--scenario", "revoked")
        self.assertEqual((code, error), (2, "Current correction answer unavailable.\n"))
        self.assertEqual(output.count("Current east.pass    conflict"), 1)
        self.assertNotIn("renewed", output)
