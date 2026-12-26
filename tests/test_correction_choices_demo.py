"""End-to-end checks for the read-only map export conversation."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples import correction_choices_demo as demo
from premisewire import WireError

SHORT = """QA says, "Please correct my midnight map export result."
Which result did you mean?
qa:5 west.midnight West midnight map export passed.
qa:4 !east.midnight East midnight map export failed.
Show all
None of these
"""
EXPANDED = (
    SHORT
    + """All active QA reports, oldest first
qa:2 east.dawn East dawn map export passed.
qa:4 !east.midnight East midnight map export failed.
qa:5 west.midnight West midnight map export passed.
qa:6 labels.synced Midnight label sync finished.
qa:7 tides.loaded Morning tide data loaded.
None of these
"""
)
UNCHANGED = "No records changed.\n"
REFUSED = "Could not verify this choice. No records changed.\n"


class CorrectionChoicesDemo(unittest.TestCase):
    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_display_alone_leaves_both_menus_unanswered(self):
        self.assertEqual(self.call(), (0, SHORT + UNCHANGED, ""))
        self.assertEqual(self.call("--show-all"), (0, EXPANDED + UNCHANGED, ""))

    def test_only_an_explicit_displayed_id_reaches_review(self):
        current = demo.journal()
        before = current.pin, current.update()
        with patch.object(demo, "journal", return_value=current):
            for flags, menu, key in [((), SHORT, "qa:4"), (("--show-all",), EXPANDED, "qa:2")]:
                with self.subTest(key=key):
                    self.assertEqual(
                        self.call(*flags, "--select", key),
                        (0, menu + f"QA selected {key} for review.\n" + UNCHANGED, ""),
                    )
        self.assertEqual((current.pin, current.update()), before)

    def test_none_requests_clarification_from_either_menu(self):
        question = 'Reviewer asks, "Which run should we look at?"\n'
        self.assertEqual(self.call("--none"), (0, SHORT + question + UNCHANGED, ""))
        self.assertEqual(
            self.call("--show-all", "--none"), (0, EXPANDED + question + UNCHANGED, "")
        )

    def test_unlisted_withdrawn_foreign_and_malformed_answers_are_withheld(self):
        for choice in ("qa:2", "qa:1", "qa:3", "ops:1", "qa:04", "private note", ""):
            with self.subTest(choice=choice):
                self.assertEqual(self.call("--select", choice), (2, SHORT, REFUSED))

    def test_change_before_final_answer_blocks_selection_expansion_and_none(self):
        for scenario, message in (
            ("withdrawn", "QA withdrew the West report before answering.\n"),
            ("renewed", "The host renewed display permission before QA answered.\n"),
        ):
            for flags, menu in (
                (("--select", "qa:4"), SHORT),
                (("--show-all",), SHORT),
                (("--none",), SHORT),
                (("--show-all", "--select", "qa:2"), EXPANDED),
            ):
                with self.subTest(scenario=scenario, flags=flags):
                    self.assertEqual(
                        self.call(*flags, "--scenario", scenario), (2, menu + message, REFUSED)
                    )

    def test_failed_checks_hide_unverified_labels_answers_and_errors(self):
        with patch.object(demo, "verify_correction_choices", side_effect=WireError("private")):
            self.assertEqual(self.call(), (2, "", REFUSED))
        with patch.object(demo, "verify_correction_choice", side_effect=WireError("private")):
            self.assertEqual(self.call("--show-all"), (2, SHORT, REFUSED))
            self.assertEqual(self.call("--select", "qa:4"), (2, SHORT, REFUSED))
