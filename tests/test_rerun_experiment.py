"""Check the synthetic CI comparison and the assumptions behind its counts."""

import unittest

from experiments.reruns import _export, _named, _smallest, benchmark


class RerunExperimentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark()

    def test_factorial_coverage_and_baselines(self):
        row = self.results["reruns"]
        repeats = 3**2 * 2  # Previous combinations times optional job outcomes.
        self.assertEqual(row["cases"], repeats * 8**2)
        self.assertEqual(row["supported"], repeats)
        self.assertEqual(row["refuted"], repeats * (8**2 - 6**2))
        self.assertEqual(row["unknown"], repeats * (6**2 - 1))
        # One previous pair supported, five refuted and three unknown.
        unchanged = 2 * (1 + 5 * 28 + 3 * 35)
        self.assertEqual(row["stale_same_verdict"], unchanged)
        self.assertEqual(row["verdict_changes"], row["cases"] - unchanged)
        self.assertEqual(row["previous_support_lost"], 2 * (8**2 - 1))
        self.assertEqual(row["revisit_count"], 2 * row["cases"])
        self.assertEqual(row["rollup_wrong"], 366)
        self.assertEqual(row["rollup_false_support"], 55)
        self.assertEqual(row["rollup_retained_stale_support"], 8)
        self.assertEqual(row["rollup_missed_changes"], 114)
        self.assertEqual(row["rollup_spurious_changes"], 267)

    def test_conclusions_can_suffice_on_the_decisive_subset(self):
        row = self.results["decisive_subset"]
        self.assertEqual(row["cases"], 2**2 * 3**2)
        self.assertEqual(row["stale_same_verdict"], 1 + 3 * 8)
        self.assertEqual(row["rollup_wrong"], 0)
        self.assertEqual(row["rollup_missed_changes"], 0)
        self.assertEqual(row["rollup_spurious_changes"], 0)

    def test_missing_and_optional_jobs_distinguish_the_two_baselines(self):
        partial = _export(2, ("success", "missing", "success"), ("success", "success"))
        self.assertEqual(partial["conclusion"], "success")
        jobs, signals, _ = _named(partial)
        self.assertEqual(set(jobs), {"Build"})
        self.assertEqual(signals, {"Build": 1, "Tests": 0})
        optional = _export(2, ("success", "success", "failure"))
        self.assertEqual(optional["conclusion"], "failure")
        self.assertEqual(min(_named(optional)[1].values()), 1)

    def test_joint_and_alternative_explanations(self):
        row = self.results["reruns"]
        self.assertEqual(row["joint_changes"], 98)
        self.assertEqual(row["alternative_groups"], 82)
        passed = {"Build": 1, "Tests": 1}
        blocked = {"Build": -1, "Tests": -1}
        self.assertEqual(_smallest(blocked, passed), [["Build", "Tests"]])
        self.assertEqual(_smallest(passed, blocked), [["Build"], ["Tests"]])
        self.assertEqual(_smallest({"Build": -1, "Tests": 1}, {"Build": 1, "Tests": -1}), [])

    def test_progress_can_leave_a_receipt_current(self):
        row = self.results["same_attempt"]
        self.assertEqual(row["cases"], 11)
        self.assertEqual(row["verdict_changes"], 4)
        self.assertEqual(row["current_with_revisit"], 4)
        self.assertEqual(row["stale_same_verdict"], 1)
        self.assertEqual(row["rollup_wrong"], 2)
        self.assertEqual(row["rollup_false_support"], 1)
        self.assertEqual(row["rollup_spurious_changes"], 3)
