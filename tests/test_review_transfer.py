"""Reproduce the inspection counts from archived predictions, without inference."""

import unittest

from experiments.review.transfer import benchmark


class ReviewTransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark()
        cls.total = cls.results["total"]

    def test_original_failures_stay_visible(self):
        self.assertEqual(
            self.total["drafts"],
            {
                "cases": 240,
                "errors": 350,
                "wrong_verdicts": 98,
                "invalid": 19,
                "invalid_held": 2,
                "abstain": 18,
                "false_support": 23,
                "survives_every_single_fix": 4,
                "no_single_fix_matches": 6,
            },
        )

    def test_perfect_replies_settle_goals_but_leave_incomplete_drafts(self):
        for name, expected in {
            # Inspected, assumed targets, skipped errors, incomplete previews.
            "all": (908, 0, 0, 0),
            "source": (832, 0, 17, 3),
            "newest": (808, 24, 55, 13),
            "next": (708, 60, 89, 28),
            "check_targets": (768, 0, 59, 9),
        }.items():
            row = self.total[name]
            self.assertEqual(row["missed_changes"], 0)
            self.assertEqual(
                (
                    row["inspections"],
                    row["unchecked_targets"],
                    row["skipped_errors"],
                    row["incomplete_previews"],
                ),
                expected,
                name,
            )
        self.assertEqual(self.total["next"]["skipped_invalid"], 16)
        self.assertEqual(self.total["next"]["skipped_abstain"], 13)

    def test_inspection_count_is_independent_of_model_guesses(self):
        for run in ("0.6B primary", "0.6B rotated", "1.7B primary", "1.7B rotated"):
            with self.subTest(run=run):
                self.assertEqual(self.results[run]["next"]["inspections"], 177)
                self.assertEqual(self.results[run]["check_targets"]["inspections"], 192)
