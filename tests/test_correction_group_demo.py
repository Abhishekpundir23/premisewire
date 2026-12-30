"""The offline demonstration never releases part of a refused group."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from examples.correction_group_demo import main


class GroupDemoTests(unittest.TestCase):
    def example(self, scenario):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--scenario", scenario])
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "east.pass supported    west.pass supported")
        self.assertEqual(lines[2], "east.pass conflict    west.pass supported")
        self.assertEqual(lines[3], "Journal updates fetched    1")
        self.assertNotIn("missing tile", out.getvalue() + err.getvalue())
        return code, lines[4:], err.getvalue()

    def test_renewal_invalidates_whole_receipt(self):
        code, lines, error = self.example("renewed")
        self.assertEqual((code, error), (0, ""))
        self.assertIn("previous group was rejected", lines[0])
        self.assertEqual(lines[1:], ["east.pass conflict    west.pass supported"])

    def test_revoking_one_claim_withholds_both(self):
        self.assertEqual(
            self.example("revoked"), (2, [], "Current correction group unavailable.\n")
        )
