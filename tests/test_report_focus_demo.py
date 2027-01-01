"""Exercise both paths through the offline parcel desk."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples.report_focus_demo import main

OFFER = """Which morning route shows the stops in the south?
Choose a report
Morning Route … Stops
1. North
2. South
3. West
a. Show all reports
0. None of these
"""
ALL = """Choose a report
1. Morning Route North Stops
2. Morning Route South Stops
3. Morning Route West Stops
4. Evening Dispatch
5. Late Parcels
6. Returned Parcels
0. None of these
"""
PROMPT = "Your choice > "
REFUSED = "No answer shown. Start again with a fresh menu.\n"


class ParcelDesk(unittest.TestCase):
    def demo(self, *args, reply=""):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(reply)):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_short_and_expanded_selection_reach_the_identical_verified_answer(self):
        message = "Morning Route South Stops is supported (1 for, 0 against).\n"
        self.assertEqual(self.demo(), (0, OFFER + "Example user chose 2.\n" + message, ""))
        self.assertEqual(
            self.demo("--interactive", reply="a\n2\n"),
            (0, OFFER + PROMPT + ALL + PROMPT + message, ""),
        )

    def test_unlisted_report_needs_an_explicit_expansion(self):
        self.assertEqual(self.demo("--interactive", reply="5\n"), (2, OFFER + PROMPT, REFUSED))
        self.assertEqual(
            self.demo("--show-all"),
            (
                0,
                OFFER + "Example user chose a.\n" + ALL + "Example user chose 5.\n"
                "Late Parcels is supported (1 for, 0 against).\n",
                "",
            ),
        )

    def test_decline_or_end_of_input_at_either_prompt(self):
        for reply in ("", "0\n", "a\n", "a\n0\n"):
            with self.subTest(reply=reply):
                shown = OFFER + PROMPT + (ALL + PROMPT if reply.startswith("a") else "")
                self.assertEqual(
                    self.demo("--interactive", reply=reply),
                    (0, shown + "No report selected.\n", ""),
                )

    def test_a_second_expansion_and_hidden_report_are_unavailable(self):
        for reply in ("a\na\n", "a\n7\n", "a\n01\n"):
            with self.subTest(reply=reply):
                self.assertEqual(
                    self.demo("--interactive", reply=reply),
                    (2, OFFER + PROMPT + ALL + PROMPT, REFUSED),
                )

    def test_change_blocks_decline_selection_and_expansion_before_display(self):
        for scenario in ("revoked", "renewed", "corrected"):
            for key in ("0", "2", "a"):
                with self.subTest(scenario=scenario, key=key):
                    self.assertEqual(
                        self.demo("--interactive", "--scenario", scenario, reply=key + "\n"),
                        (2, OFFER + PROMPT, REFUSED),
                    )
