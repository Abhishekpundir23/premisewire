"""Count both directions of the exchange and check the paired analysis."""

import unittest
from itertools import permutations
from statistics import median

from experiments.journal_partial.timing import METHODS, ORDERS, ROUNDS, WARMUPS, sweep


class PartialTimingTests(unittest.TestCase):
    def test_pay_for_inventory_even_when_the_sender_replies_inline(self):
        for history, request, missing in (("empty", 2, 4), ("stale", 80, 3), ("one", 80, 2)):
            with self.subTest(history=history):
                tx = sweep(4, 16, history, rounds=1, warmups=0)["transfers"]
                self.assertEqual(tx["inline"]["first"], 120)
                self.assertEqual(tx["partial"]["inventory"], request)
                # PWB1 header and two nonempty writer prefixes, then 20 bytes per row.
                self.assertEqual(tx["partial"]["suffix"], 69 + 2 * 37 + 20 * missing)
                self.assertEqual(tx["partial"]["first"], request + 40 + tx["partial"]["suffix"])
                self.assertEqual(tx["choose"]["route"], "smaller-inline")
                self.assertEqual(tx["choose"]["total"], request + 240)
        bad = sweep(4, 16, "fork", rounds=1, warmups=0)["transfers"]
        for method in ("partial", "choose"):
            self.assertEqual(bad[method]["route"], "refused")
            self.assertEqual(bad[method]["first"], bad["inline"]["first"] + 80)
            self.assertEqual(bad[method]["total"], bad["inline"]["total"] + 80)

    def test_a_smaller_reply_may_pay_for_the_request_only_after_a_retry(self):
        tx = sweep(4, 16, "complete", rounds=1, warmups=0)["transfers"]
        self.assertEqual(tx["partial"], tx["choose"])
        self.assertEqual(tx["choose"]["suffix"], 0)
        self.assertEqual(tx["choose"]["first"], 159 + 40)
        self.assertGreater(tx["choose"]["first"], tx["inline"]["first"])
        self.assertEqual(tx["choose"]["total"], 159 + 80)
        self.assertLess(tx["choose"]["total"], tx["inline"]["total"])

    def test_order_balance_and_medians_for_large_evidence(self):
        self.assertEqual((WARMUPS, ROUNDS), (2, 12))
        self.assertCountEqual(ORDERS, permutations(METHODS))
        result = sweep(4, 512, "one")
        tx = result["transfers"]
        self.assertEqual(tx["partial"], tx["choose"])
        self.assertEqual(tx["partial"]["first"], 80 + 40 + 143 + 2 * 516)
        self.assertLess(tx["partial"]["first"], tx["inline"]["first"])
        samples = result["samples"]
        self.assertEqual([r["order"] for r in samples], list(ORDERS) * 2)
        for name, metrics in result["median_ns"].items():
            for field, ns in metrics.items():
                self.assertEqual(ns, int(median(r["ns"][name][field] for r in samples)))
                if name != "inline":
                    wins = sum(r["ns"][name][field] < r["ns"]["inline"][field] for r in samples)
                    self.assertEqual(wins, result["wins"][name][field])
            for clock in ("cpu", "wall"):
                self.assertGreaterEqual(metrics["total_" + clock], metrics["first_" + clock])
