"""Check the experimental scoring against small, hand-countable policies."""

import unittest

from experiments.questions import benchmark, measure


class QuestionsExperimentTest(unittest.TestCase):
    def test_joint_requirement(self):
        result = measure(
            "ready",
            """wire 1 both
            source review a b unrelated
            rule go ready <- a & b
            """,
        )
        self.assertEqual(result["outcomes"], {"supported": 1, "unknown": 8})
        # One "yes, yes" requires two answers. Each other world has a
        # one-answer certificate, though we might ask the wrong question first.
        self.assertEqual(result["minimum"], 2 + 8)
        self.assertEqual(result["methods"]["all"]["questions"], 18)
        for method in ("adaptive", "best_fixed", "dependency"):
            row = result["methods"][method]
            self.assertEqual(row["questions"], 9 + 3)
            self.assertEqual(row["redundant"], 2)
            self.assertEqual(row["wrong"], 0)

    def test_duplicate_disagreement_is_one_question(self):
        result = measure(
            "clear",
            """wire 1 dispute
            source first clear
            source second clear
            first:1 + clear "Pass one"
            first:2 + clear "Pass two"
            second:1 + !clear "Failure one"
            second:2 + !clear "Failure two"
            """,
        )
        self.assertEqual(result["outcomes"], {"supported": 1, "refuted": 1, "conflict": 1})
        self.assertEqual(result["methods"]["adaptive"]["questions"], 3)
        self.assertEqual(result["methods"]["adaptive"]["unresolved"], 1)
        row = result["methods"]["missing_only"]
        self.assertEqual(row["questions"], 0)
        self.assertEqual(row["wrong"], 2)
        self.assertEqual(row["premature"], 3)
        self.assertEqual(row["missed_conflicts"], 2)

    def test_full_replay_and_reference_totals(self):
        result = benchmark()
        self.assertEqual(result["worlds"], 5 * 3**4)
        self.assertEqual(result["minimum"], 749)
        expected = {"all": 1620, "dependency": 1035, "best_fixed": 963, "adaptive": 945}
        for method, total in expected.items():
            with self.subTest(method=method):
                row = result["methods"][method]
                self.assertEqual(row["questions"], total)
                self.assertEqual(row["excess"], total - result["minimum"])
                self.assertLessEqual(row["redundant"], row["excess"])
                self.assertEqual(row["unresolved"], 223)
                self.assertEqual(row["missed_conflicts"], 0)
                self.assertEqual(row["premature"], 0)
                self.assertEqual(row["wrong"], 0)
        missing = result["methods"]["missing_only"]
        self.assertEqual(missing["missed_conflicts"], 33)
        self.assertEqual(missing["false_support"], 16)
        self.assertEqual(missing["wrong"], 33)
        self.assertEqual(missing["premature"], 93)
