"""Scripted denominator checks for paired comparisons with known omissions."""

import unittest

from experiments.trial import benchmark, demo_html


class TrialStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = benchmark(details=True)
        cls.scenarios = cls.study["scenarios"]

    def test_demo_is_labeled_and_does_not_display_duration_placeholders(self):
        page = demo_html()
        self.assertIn("Scripted demonstration.", page)
        self.assertIn('"timing_pairs":0', page)
        self.assertNotIn('"elapsed_ms":1', page)
        self.assertNotIn("__TRIAL_NOTE__", page)

    def test_allocation_across_the_two_splits(self):
        self.assertEqual(self.study["manual_runs"], {"left": 4, "right": 5})
        groups = self.study["order"]
        self.assertEqual(len({row["run_id"] for row in groups}), 9)
        self.assertEqual(
            {key for row in groups for key in row["cases"]},
            {f"run-{i:02d}-{step}" for i in range(1, 10) for step in (1, 2)},
        )
        for row in groups:
            self.assertEqual({row["manual"], row["assisted"]}, {"left", "right"})
        self.assertEqual(
            [row["manual"] for row in groups if row["split"] == "development"],
            ["left", "right"] * 3,
        )
        self.assertEqual(
            [row["manual"] for row in groups if row["split"] == "holdout"],
            ["right", "left", "right"],
        )

    def test_scripted_durations_never_estimate_savings(self):
        self.assertTrue(self.study["scripted_only"])
        self.assertTrue(self.study["duration_placeholders"])
        for name, summary in self.scenarios.items():
            with self.subTest(scenario=name):
                self.assertEqual((summary["eligible"], summary["runs"]), (18, 9))
                self.assertIsNone(summary["manual_median_us"])
                self.assertIsNone(summary["assisted_median_us"])
                self.assertIsNone(summary["reduction_bps"])

    def test_complete_key_and_prior_status_shortcut(self):
        for name, conflicts in (("agreement", 0), ("conflict", 14)):
            summary = self.scenarios[name]
            self.assertEqual(summary["conflicts"], conflicts)
            self.assertEqual(summary["paired_errors"], dict(manual=conflicts, assisted=0))
            for key in ("reference_pairs", "answer_pairs", "scored_pairs", "timing_pairs"):
                self.assertEqual(summary[key], 18)
            self.assertEqual(summary["timing_runs"], 9)
            for method, stats in summary["methods"].items():
                for key in ("assigned", "answered", "timed", "scored"):
                    self.assertEqual(stats[key], 18)
                wrong = name == "conflict" and method == "manual"
                self.assertEqual(
                    (stats["errors"], stats["status_errors"], stats["receipt_errors"]),
                    (14, 10, 14) if wrong else (0, 0, 0),
                )
                self.assertEqual(
                    (stats["positives"], stats["false_positives"]),
                    (5, 3) if wrong else (6, 0),
                )

    def test_attrition_and_corrections_use_distinct_denominators(self):
        summary = self.scenarios["attrition"]
        self.assertEqual(summary["paired_errors"], dict(manual=9, assisted=1))
        # Three missing or incomplete references and three *other* pairs
        # missing an answer. Two answered pairs lack complete durations.
        for key, expected in dict(
            reference_pairs=15,
            answer_pairs=15,
            scored_pairs=12,
            conflicts=10,
            timing_pairs=13,
            timing_runs=8,
        ).items():
            self.assertEqual(summary[key], expected, key)
        for method, stats in summary["methods"].items():
            for key, expected in dict(
                assigned=18, answered=16, skipped=1, unstarted=1, scored=13
            ).items():
                self.assertEqual(stats[key], expected, key)
            manual = method == "manual"
            self.assertEqual((stats["corrected"], stats["timed"]), (2, 14) if manual else (1, 16))
            self.assertEqual(
                (stats["errors"], stats["status_errors"], stats["receipt_errors"]),
                (10, 8, 10) if manual else (1, 1, 1),
            )
            self.assertEqual(
                (stats["positives"], stats["false_positives"]),
                (2, 2) if manual else (4, 0),
            )

    def test_incomplete_and_revised_cases(self):
        rows = {r["id"]: r for r in self.study["details"]["attrition"]}
        self.assertEqual(
            {k for k, r in rows.items() if not r["timed"]},
            {"run-01-2", "run-02-1", "run-02-2", "run-05-1", "run-06-2"},
        )
        # A conflict can exist without a complete reference. It stays unscored.
        self.assertTrue(rows["run-05-2"]["conflict"])
        self.assertEqual(rows["run-05-2"]["manual"]["differences"], [])
        # An unchanged repeat and a resumed skip have two attempts but no correction.
        for key in ("run-03-1", "run-06-1"):
            assisted = rows[key]["assisted"]
            self.assertEqual((assisted["attempts"], assisted["corrections"]), (2, 0))
        self.assertEqual(rows["run-01-1"]["manual"]["differences"], [])
        self.assertEqual(rows["run-03-2"]["assisted"]["differences"], ["status", "receipt_current"])
