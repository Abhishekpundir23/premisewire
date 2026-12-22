"""Controls for the independent archive question study."""

import unittest
from collections import Counter
from copy import deepcopy

from experiments.build_explanation.cases import STAMP, pairs, stamp
from experiments.build_explanation.reference import allowed, check, first_batch, relation
from premisewire import explain_build, pin_build


def _report(a, b):
    left, right = a["captures"], b["captures"]
    host = pin_build(left, right, left_mode=a["mode"], right_mode=b["mode"])
    return explain_build(left, right, expected=host)


class ExplanationStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = list(pairs())
        cls.rows = {name: (a, b) for _, name, a, b in cls.samples}

    def test_frozen_matrix_and_controls(self):
        self.assertEqual(stamp(self.samples), STAMP)
        self.assertEqual(len(self.rows), 1024)
        self.assertEqual(
            Counter(group for group, *_ in self.samples),
            dict(matrix=256, controls=17, orders=676, recorded=75),
        )

    def test_first_batch_recurrence_matches_explicit_orders(self):
        for width in range(2, 7):
            orders = allowed(dict.fromkeys(range(1, width + 1), 2), "snapshots")
            self.assertEqual(first_batch(width), Counter(relation(s, 1, 2) for s in orders))
        a, b = self.rows["sixteen"]
        self.assertEqual(sum(first_batch(16).values()), 5315654681981355)
        check(_report(a, b), a, b)

    def test_one_record_can_rule_out_a_shared_history(self):
        a, b = self.rows["SSS-2"]
        report = _report(a, b)
        selected, first, known, best = check(report, a, b)
        self.assertEqual(best, 2)
        self.assertEqual(sum(b["evidence"] == "different" for b in known.values()), 2)
        self.assertEqual([s["evidence"] for s in first.values()], ["uncertain"] * 3)
        self.assertEqual(selected["before"]["shared"], 3)
        self.assertEqual(selected["before"]["evidence"], "uncertain")
        self.assertEqual(selected["together"]["evidence"], "different")
        self.assertEqual(selected["after"]["evidence"], "different")
        wrong = deepcopy(report)
        wrong["examples"]["alternative"] = wrong["examples"]["matching"]
        with self.assertRaisesRegex(ValueError, "unrelated question"):
            check(wrong, a, b)
        wrong = deepcopy(report)
        wrong["outcomes"]["before"]["shared"] -= 1
        with self.assertRaisesRegex(ValueError, "remaining schedules"):
            check(wrong, a, b)

    def test_wrong_first_conflict_fails_reference(self):
        for name in ("early_timeout", "order", "known_batch"):
            a, b = self.rows[name]
            report = _report(a, b)
            self.assertIsNone(check(report, a, b))
            report["reason"]["left"][0] = 0
            with self.assertRaisesRegex(ValueError, "incorrect reason"):
                check(report, a, b)
