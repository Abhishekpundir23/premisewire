"""Check the small-history oracle without running the cross-runtime matrix."""

import unittest
from collections import Counter

from experiments.journal_gaps.cases import controls, histories
from experiments.journal_gaps.oracle import Worlds, comparison


class ReleaseWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {c.name: c for c in controls()}

    def test_every_tie_and_flag_without_reordering_security(self):
        desks = list(histories())
        self.assertEqual(len(set(desks)), 42)
        self.assertEqual(Counter(map(len, desks)), {1: 2, 2: 16, 3: 24})
        for groups in desks:
            ids = [row.split()[0] for _, records in groups for row in records]
            self.assertEqual(sorted(ids), ["runner:2", "security:1", "security:2"])
            self.assertLess(ids.index("security:1"), ids.index("security:2"))

    def test_holds_in_two_gaps_can_show_the_same_verdict_sequence(self):
        case = self.cases["two_gaps"]
        a, b = Worlds(case.left), Worlds(case.right)
        self.assertEqual((a.raw, a.schedules, b.raw), (4, 4, 1))
        self.assertEqual(
            comparison(a.verdict, b.verdict),
            dict(left=3, right=1, shared=1, result="uncertain"),
        )
        self.assertEqual(len(a.evidence), 4)

    def test_two_mixed_gaps_still_expose_conflict(self):
        case = self.cases["mixed_vs_atomic"]
        a, b = Worlds(case.left), Worlds(case.right)
        self.assertEqual((a.raw, a.schedules), (9, 1))
        self.assertEqual(a.verdict, {("unknown", "supported", "conflict", "supported")})
        self.assertEqual(comparison(a.verdict, b.verdict)["result"], "different")

    def test_unrestricted_reference_exceeds_the_reader_limit(self):
        case = self.cases["split_11"]
        a, b = Worlds(case.left), Worlds(case.right)
        self.assertEqual(a.schedules, 512)
        self.assertEqual(comparison(a.verdict, b.verdict)["result"], "same")
        self.assertEqual(comparison(a.evidence, b.evidence)["result"], "different")
