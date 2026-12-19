"""Check the benchmark's decisions and measurement shape, independent of wall time."""

import tracemalloc
import unittest
from copy import deepcopy
from unittest.mock import patch

from experiments.interval.corpus import cases
from experiments.policy_queue import cost
from experiments.policy_queue.fixtures import direct, request


class QueueCost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.histories = {case.scenario: case for case in cases() if case.block == 1}

    def test_same_goals_and_results_across_policy_counts(self):
        case = self.histories["recovered1"]
        decisions = {}
        for n, policies in cost.SHAPES:
            with self.subTest(n=n, policies=policies):
                auth, files = request(case, n, policies)
                self.assertEqual(len(files), policies)
                self.assertEqual(len(auth["questions"]), n)
                expected = direct(case, auth, files)
                self.assertEqual(cost.full(case, auth, files), expected)
                self.assertEqual(cost._queue(case, auth, files), expected)
                pairs = [(item["goal"], item["status"]) for item in expected["answers"]]
                self.assertEqual(pairs, decisions.setdefault(n, pairs))
        self.assertEqual(set(decisions), {1, 4, 16, 32})

    def test_signed_rules_and_denial(self):
        for scenario, statuses in (
            ("steady1", ["refuted", "supported", "refuted", "refuted"]),
            ("recovered1", ["supported", "conflict", "refuted", "refuted"]),
            ("unresolved", ["unknown", "unknown", "refuted", "unknown"]),
            ("failed", ["supported", "refuted", "refuted", "supported"]),
        ):
            case = self.histories[scenario]
            auth, files = request(case, 4, 1)
            expected = direct(case, auth, files)
            self.assertEqual([a["status"] for a in expected["answers"]], statuses)
            self.assertEqual(cost.full(case, auth, files), expected)
            self.assertEqual(cost._queue(case, auth, files), expected)
        denied = self.histories["revoked"]
        auth, files = request(denied, 1, 1)
        with patch("experiments.policy_queue.fixtures.lookup", side_effect=AssertionError):
            self.assertEqual(direct(denied, auth, files), {"action": "deny"})
        self.assertEqual(cost.full(denied, auth, files), {"action": "deny"})

    def test_measured_answers_checked_in_both_passes(self):
        if tracemalloc.is_tracing():
            self.skipTest("caller already tracing")
        case = self.histories["steady1"]
        args = (case, *request(case, 1, 1))
        for metric in ("ns", "peak_bytes"):
            with self.assertRaisesRegex(ValueError, "differs"):
                cost._sample(direct, args, {"action": "deny"}, metric)
            self.assertFalse(tracemalloc.is_tracing())

    def test_report_requires_complete_ordered_matrix(self):
        # Substitute a constant for each timing to keep CI deterministic and fast.
        with (
            patch.object(tracemalloc, "is_tracing", return_value=False),
            patch.object(cost, "cases", return_value=list(self.histories.values())),
            patch.object(cost, "_sample", return_value=1) as sample,
        ):
            result = cost.measure()
        self.assertEqual(result["samples"], 12)
        self.assertEqual(len(result["rows"]), 9)
        self.assertEqual(sample.call_count, 9 * 3 * (1 + 2 * 12))
        for change in (
            lambda report: report.update(samples=3),
            lambda report: report["rows"].pop(),
            lambda report: report["rows"].reverse(),
            lambda report: report["rows"][0].update(n=True),
            lambda report: report["rows"][0]["direct"].update(ns=1.5),
            lambda report: report["rows"][0]["queue"].update(peak_bytes=0),
            lambda report: report["rows"][0]["full"].pop("ns"),
        ):
            bad = deepcopy(result)
            change(bad)
            with self.assertRaises(ValueError):
                cost.validate(bad)
