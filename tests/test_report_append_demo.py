"""Exercise the ferry desk's stable positions and two confirmation paths."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples.report_append_demo import main

OFFER = """Can I see the harbor ferry departures?
Choose a report
Harbor Ferry … Departures
1. East
2. West
3. Island
a. Show all reports
0. None of these
"""
EXTRA = """Other reports
4. Airport Shuttle
5. Baggage Desk
6. Shuttle Delays
"""
PROMPT = "Your choice > "
REFUSED = "No answer shown. Start again with a fresh menu.\n"
WEST = "Harbor Ferry West Departures is supported.\n"


class FerryDesk(unittest.TestCase):
    def demo(self, *args, reply=""):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(reply)):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_scripted_expansion_retains_the_second_ferry_position(self):
        output = OFFER + "Example user chose a.\n" + EXTRA + "Example user chose 2.\n" + WEST
        self.assertEqual(self.demo(), (0, output, ""))

    def test_original_slot_works_before_or_after_opening_the_rest(self):
        first = OFFER + PROMPT
        self.assertEqual(self.demo("--interactive", reply="2\n"), (0, first + WEST, ""))
        self.assertEqual(
            self.demo("--interactive", reply="a\n2\n"), (0, first + EXTRA + PROMPT + WEST, "")
        )

    def test_extra_selection_requires_expansion(self):
        first = OFFER + PROMPT
        self.assertEqual(self.demo("--interactive", reply="4\n"), (2, first, REFUSED))
        output = first + EXTRA + PROMPT + "Airport Shuttle is supported.\n"
        self.assertEqual(self.demo("--interactive", reply="a\n4\n"), (0, output, ""))

    def test_decline_and_end_of_input_at_either_prompt(self):
        for reply in ("", "0\n", "a\n", "a\n0\n"):
            with self.subTest(reply=reply):
                shown = OFFER + PROMPT + (EXTRA + PROMPT if reply.startswith("a") else "")
                self.assertEqual(
                    self.demo("--interactive", reply=reply),
                    (0, shown + "No report selected.\n", ""),
                )

    def test_second_expansion_hidden_index_and_invalid_slot_are_refused(self):
        for key in ("a", "7", "02", "-1"):
            with self.subTest(key=key):
                self.assertEqual(
                    self.demo("--interactive", reply=f"a\n{key}\n"),
                    (2, OFFER + PROMPT + EXTRA + PROMPT, REFUSED),
                )

    def test_shuttle_change_blocks_expansion_or_later_ferry_reply(self):
        for scenario in ("revoked", "renewed", "corrected"):
            args = ("--interactive", "--scenario", scenario)
            with self.subTest(scenario=scenario):
                self.assertEqual(
                    self.demo(*args, "--before", reply="a\n2\n"), (2, OFFER + PROMPT, REFUSED)
                )
                self.assertEqual(
                    self.demo(*args, reply="a\n2\n"), (2, OFFER + PROMPT + EXTRA + PROMPT, REFUSED)
                )
