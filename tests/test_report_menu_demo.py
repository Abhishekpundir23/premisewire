"""Check the visible choices and confirmation flow of the local print desk."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples.report_menu_demo import main

MENU = """Which file shows how long the print jobs waited?
1. Print Queue
2. Print Queue Delays
3. Failed Prints
4. Filament Usage
0. None of these
"""
PROMPT = MENU + "Choose a report number > "
EXAMPLE = MENU + "Example user chose Print Queue Delays.\n"
REFUSED = "Current report unavailable. Start again with a fresh menu.\n"


class ReportMenuDemoTests(unittest.TestCase):
    def run_demo(self, *args, reply=""):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(reply)):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_steady_example_shows_only_visible_names_and_one_answer(self):
        answer = "Print Queue Delays is supported (1 for, 0 against).\n"
        self.assertEqual(self.run_demo(), (0, EXAMPLE + answer, ""))

    def test_interactive_choice_distinguishes_overlapping_names(self):
        answer = "Print Queue is supported (1 for, 0 against).\n"
        self.assertEqual(self.run_demo("--interactive", reply="1\n"), (0, PROMPT + answer, ""))

    def test_decline_and_end_of_input_both_leave_the_question_unanswered(self):
        for reply in ("0\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(
                    self.run_demo("--interactive", reply=reply),
                    (0, PROMPT + "No report selected.\n", ""),
                )

    def test_hidden_index_and_malformed_choices_never_fall_back_to_a_guess(self):
        for reply in ("5\n", "02\n", "Print Queue\n", "\n"):
            with self.subTest(reply=reply):
                self.assertEqual(
                    self.run_demo("--interactive", reply=reply),
                    (2, PROMPT, "No valid choice. No answer shown.\n"),
                )

    def test_revocation_and_correction_require_a_fresh_menu(self):
        for change in ("revoked", "corrected"):
            with self.subTest(change=change):
                self.assertEqual(self.run_demo("--scenario", change), (2, EXAMPLE, REFUSED))
