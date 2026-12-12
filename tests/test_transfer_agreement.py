"""Compare unanimity, endpoint agreement and independent report choices."""

import unittest
from unittest.mock import patch

from experiments.transfer import checkers
from experiments.transfer.agreement import agreement
from premisewire import parse

_POLICY, _ = parse("""wire 1 routing
source agent a b other
rule direct ready <- a
rule alternate ready <- b
rule blocked !ready <- !a & !b
""")


def _row(seq, atom="a", ref=None):
    return {"id": f"agent:{seq}", "atom": atom, "text": f"Report {seq}", "ref": ref}


class AgreementTest(unittest.TestCase):
    def test_same_endpoint_verdict_can_hide_an_opposite_reading(self):
        reports = [_row(1), _row(2, "b")]
        first, second = ["yes", "no"], ["no", "yes"]
        expected = {
            "strict": "abstain",
            "endpoints": "supported",
            "mixed": "abstain",
            "possible": ["refuted", "supported"],
            "evaluated": 4,
            "combinations": 4,
        }
        self.assertEqual(agreement(_POLICY, reports, first, second, "ready"), expected)
        self.assertEqual(agreement(_POLICY, reports, second, first, "ready"), expected)

    def test_every_valid_four_state_result_can_be_unanimous(self):
        for labels, verdict in (
            (["yes", "yes"], "supported"),
            (["no", "unclear"], "refuted"),
            (["unclear", "unclear"], "unknown"),
            (["yes", "no"], "conflict"),
        ):
            with self.subTest(labels=labels):
                result = agreement(_POLICY, [_row(1), _row(2)], labels, labels, "a")
                self.assertEqual(result["possible"], [verdict])
                self.assertEqual(result["evaluated"], 1)
                for method in ("strict", "endpoints", "mixed"):
                    self.assertEqual(result[method], verdict)

    def test_invalid_or_abstaining_readings_cannot_certify_a_verdict(self):
        for first, second, possible in (
            ("withdraw", "withdraw", ["invalid"]),
            ("abstain", "abstain", ["abstain"]),
            ("yes", "abstain", ["abstain", "supported"]),
            ("yes", "withdraw", ["invalid", "supported"]),
        ):
            with self.subTest(first=first, second=second):
                result = agreement(_POLICY, [_row(1)], [first], [second], "a")
                self.assertEqual(result["possible"], possible)
                for method in ("strict", "endpoints", "mixed"):
                    self.assertEqual(result[method], "abstain")

    def test_mixing_can_invalidate_a_targeted_withdrawal(self):
        reports = [_row(1), _row(2), _row(3, ref="agent:1")]
        first = ["yes", "no", "withdraw"]
        second = ["unclear", "no", "unclear"]
        result = agreement(_POLICY, reports, first, second, "a")
        self.assertEqual(result["endpoints"], "refuted")
        self.assertEqual(result["mixed"], "abstain")
        self.assertEqual(result["possible"], ["conflict", "invalid", "refuted"])
        self.assertEqual(result["evaluated"], 4)

    def test_irrelevant_disagreements_and_inclusive_limit(self):
        reports = [_row(1)] + [_row(i, "other") for i in range(2, 11)]
        for n in (1, 8, 9):
            with self.subTest(disagreements=n):
                first = ["yes"] * len(reports)
                second = ["no" if 1 <= i <= n else "yes" for i in range(len(reports))]
                result = agreement(_POLICY, reports, first, second, "a")
                self.assertEqual(result["strict"], "abstain")
                self.assertEqual(result["endpoints"], "supported")
                self.assertEqual(result["combinations"], 2**n)
                self.assertEqual(result["evaluated"], 2**n if n <= 8 else 0)
                self.assertEqual(result["possible"], ["supported"] if n <= 8 else [])
                self.assertEqual(result["mixed"], "supported" if n <= 8 else "abstain")

    def test_bad_lengths(self):
        for first, second in (([], ["yes"]), (["yes"], []), ([], [])):
            with self.assertRaises(ValueError):
                agreement(_POLICY, [_row(1)], first, second, "a")

    def test_checker_divergence_in_late_mixed_reading_is_visible(self):
        original = checkers.conventional

        def faulty(policy, reports, labels, goal):
            if labels == ["no", "no"]:
                return "invalid"
            return original(policy, reports, labels, goal)

        with patch.object(checkers, "conventional", side_effect=faulty):
            with self.assertRaisesRegex(RuntimeError, "checker disagreement"):
                agreement(_POLICY, [_row(1), _row(2, "b")], ["yes", "no"], ["no", "yes"], "ready")
