"""Boundary cases for the frozen scheduler. CI never assumes one method is faster."""

import unittest
from copy import deepcopy
from statistics import median

from experiments.watch_batch import check, prepare, trial, verify_plan
from experiments.watch_batch.routes import SCHEDULES
from experiments.watch_batch.timing import METHODS, ROUNDS, _sweep, summarize

CASES = {spec.name: spec for spec in SCHEDULES}


class BatchStudyTests(unittest.TestCase):
    def test_frozen_choice_and_thresholds(self):
        verify_plan()
        self.assertEqual(len(CASES), len(SCHEDULES))
        for case, n, rules, potential, strategy in (
            ("seven", 7, 8, 56, "incremental"),
            ("eight", 8, 8, 64, "batch"),
            ("narrow", 96, 7, 672, "incremental"),
            ("local15", 15, 32, 120, "incremental"),
            ("local16", 16, 32, 128, "batch"),
        ):
            with self.subTest(case=case):
                self.assertEqual(
                    trial(CASES[case])["plan"],
                    dict(publications=n, rules=rules, potential=potential, strategy=strategy),
                )

    def test_equal_reach_can_hide_very_different_work(self):
        for case, rules, verdicts, evidence in (
            ("shared", 2048, 256, 0),
            ("inactive", 256, 0, 256),
            ("replacement", 0, 0, 256),
        ):
            with self.subTest(case=case):
                counts = trial(CASES[case])["counts"]
                self.assertEqual(counts["potential"], 2048)
                self.assertEqual(
                    (counts["rules"], counts["verdicts"], counts["evidence"]),
                    (rules, verdicts, evidence),
                )

    def test_a_missing_boundary_differs_from_a_single_save(self):
        combined = trial(CASES["combined"])
        gaps = trial(CASES["gaps"])
        self.assertEqual(combined["plan"], gaps["plan"])
        self.assertNotEqual(combined["sha256"], gaps["sha256"])
        self.assertEqual(combined["counts"]["unknown"], 0)
        self.assertEqual(gaps["counts"]["unknown"], 16)
        for item in (combined, gaps):
            self.assertEqual(item["counts"]["rules"], 0)

    def test_every_timed_result_is_checked(self):
        saved, end, key = prepare(CASES["one"])
        row = _sweep(saved, end, key)
        self.assertEqual(set(row["samples_ns"]), set(METHODS))
        self.assertGreaterEqual(ROUNDS, 9)
        for method in METHODS:
            data = row["samples_ns"][method]
            self.assertEqual(len(data), ROUNDS)
            self.assertEqual(median(data), row["median_ns"][method])
        broken = deepcopy(key.receipts)
        broken["send0"]["facts"].clear()
        with self.assertRaisesRegex(ValueError, "receipts"):
            check((key.report, broken), key)
        incorrect = deepcopy(key.report)
        incorrect["steps"][0]["changes"].clear()
        with self.assertRaisesRegex(ValueError, "report"):
            check((incorrect, key.receipts), key)

    def test_slow_choice_is_distinct_from_planner_overhead(self):
        def row(selected, incremental, batch, auto):
            costs = dict(incremental=incremental, batch=batch, auto=auto)
            return dict(selected=selected, median_ns=costs)

        summary = summarize(
            {
                "a": row("batch", 40, 60, 58),
                "b": row("incremental", 9, 15, 10),
                "tie": row("batch", 6, 6, 10),
            }
        )
        self.assertEqual(
            summary,
            dict(
                total_ns=dict(incremental=55, batch=81, auto=78),
                best_fixed_per_case_ns=55,
                chosen_fixed_ns=75,
                losses=["a"],
                loss_count=1,
                selection_loss_ns=20,
                auto_overhead_ns=3,
            ),
        )
