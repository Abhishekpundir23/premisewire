"""Check the inspection experiment's oracle, baselines and reported totals."""

import unittest

from experiments.review.cases import CASES
from experiments.review.study import _omission, benchmark, replay_table


class ReviewExperimentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark()

    def test_two_corrections_are_needed_together(self):
        case = CASES[0]
        table = replay_table(case)
        truth = tuple(report.truth for report in case.reports)
        yes = ("yes",) * 4
        self.assertEqual(table[yes], "supported")
        self.assertEqual(table[(truth[0], *yes[1:])], "supported")
        self.assertEqual(table[(*yes[:3], truth[3])], "supported")
        self.assertEqual(table[truth], "unknown")
        self.assertNotIn(("unclear", "yes", "yes", "report:editor:1"), table)
        self.assertEqual(_omission(table, yes, truth), ({2}, "supported"))

    def test_withdrawal_target_alone_can_reverse_decision(self):
        case = CASES[1]
        table = replay_table(case)
        truth = tuple(report.truth for report in case.reports)
        self.assertEqual(table[truth], "refuted")
        self.assertEqual(table[(*truth[:3], "event:gate:2")], "supported")

    def test_available(self):
        group = self.results["available"]
        self.assertEqual((group["cases"], group["changed"]), (64, 32))
        methods = group["methods"]
        for method, count in (("all", 256), ("arrival", 256), ("newest", 160), ("next", 144)):
            row = methods[method]
            self.assertEqual(row["inspections"], count)
            self.assertEqual(row["skipped_decisive"], 0)
            self.assertEqual(row["wrong"], 0)
            self.assertEqual(row["blocked"], 0)
        self.assertEqual(methods["next"]["skipped_errors"], 56)
        self.assertEqual(methods["trust"]["wrong"], 32)
        self.assertEqual(methods["trust"]["skipped_errors"], 4 * 8 * 4)
        self.assertEqual(
            dict(methods["omit"]),
            {
                "inspections": 70,
                "skipped_errors": 103,
                "skipped_decisive": 46,
                "missed_changes": 22,
                "wrong": 26,
                "false_support": 7,
                "blocked": 0,
            },
        )

    def test_unavailable_writers_are_neither_free_answers_nor_mistakes(self):
        group = self.results["one_writer_unavailable"]
        self.assertEqual(group["cases"], 16 * (2 + 3 + 4 + 4))
        self.assertEqual(group["unavailable"], 16 * 4 * 4)
        for method, count in (("all", 576), ("arrival", 576), ("newest", 432), ("next", 400)):
            row = group["methods"][method]
            self.assertEqual(row["inspections"], count)
            self.assertEqual(row["blocked"], 16 * (2 + 1 + 3 + 1))
            self.assertEqual(row["wrong"], 0)
            self.assertEqual(row["skipped_decisive"], 0)

    def test_all_legal_readings(self):
        group = self.results["sensitivity"]
        self.assertEqual([w["cases"] for w in group["workflows"]], [135, 165, 81, 81])
        self.assertEqual(group["cases"], 462)
        self.assertEqual(
            group["inspections"], {"all": 1848, "arrival": 1736, "newest": 1051, "next": 857}
        )
