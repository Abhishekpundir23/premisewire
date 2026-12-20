"""Small representative sweeps from the paired watch study. No speed threshold in CI."""

import unittest
from collections import Counter
from itertools import islice

from experiments.changes.scenarios import cases
from experiments.watch import measure, trial
from experiments.watch.releases import chain, releases
from experiments.watch.timing import METHODS, _check, _plan, _sweep


class WatchStudyTests(unittest.TestCase):
    def test_complete_and_obscured_cuts_in_all_three_domains(self):
        # Three four-event cases. For each partition with k groups and a
        # saved cut after i, there are k-i-1 ways to lose a suffix boundary.
        fixtures = [item for item in cases() if item[0] in {"r7707", "r3374", "r6919"}]
        complete, gaps = Counter(), Counter()
        keys = set()
        for case in fixtures:
            for row in measure(case):
                k, i, j = len(row["groups"]), row["cut"], row["gap"]
                self.assertEqual(sum(row["groups"]), 4)
                self.assertLess(i + j, k)
                key = row["case"], tuple(row["groups"]), i, j
                self.assertNotIn(key, keys)
                keys.add(key)
                (gaps if j else complete).update(row["counts"])
        self.assertEqual((complete["intervals"], gaps["intervals"]), (60, 54))
        self.assertEqual((complete["rules"], complete["rule_baseline"]), (492, 646))
        self.assertEqual((complete["hashed"], complete["receipt_hashes"]), (112, 300))
        self.assertEqual((complete["returns"], gaps["returns"]), (29, 14))
        self.assertEqual((complete["unresolved"], gaps["unresolved"]), (0, 1142))

    @classmethod
    def setUpClass(cls):
        cls.small = {name: (ref, groups) for name, ref, groups in islice(releases(), 7)}

    def test_scope_shared_causes_and_proof_replacement(self):
        counts = {k: trial(*v, 1) for k, v in self.small.items()}
        for name, cost, verdicts in (("single", 2, 1), ("sparse", 2, 1), ("shared", 32, 16)):
            row = counts[name]
            self.assertEqual((row["rules"], row["verdicts"], row["hashed"]), (cost, verdicts, 0))
        replace = counts["replace"]
        self.assertEqual((replace["evidence"], replace["verdicts"], replace["rules"]), (1, 0, 0))
        self.assertEqual(replace["hashed"], 1)
        self.assertEqual(counts["unrelated"]["hashed"], 0)

    def test_whole_interrupted_and_missing_publications(self):
        separate = self.small["separate"]
        intact = trial(*separate, 1, interrupt=True)
        merged = trial(*self.small["together"], 1)
        gap = trial(*separate, 1, lost=1)
        self.assertEqual((intact["returns"], intact["verdicts"], intact["rules"]), (16, 32, 64))
        self.assertEqual((merged["returns"], merged["unresolved"], merged["rules"]), (0, 0, 0))
        self.assertEqual((gap["returns"], gap["unresolved"], gap["rules"]), (0, 64, 0))

    def test_all_layers_reevaluated_on_repeated_withdrawals(self):
        ref, groups = chain(depth=6, cycles=3)
        row = trial(ref, groups, 1)
        self.assertEqual((row["rules"], row["rule_baseline"], row["verdicts"]), (48, 48, 6))

    def test_every_timed_output_is_checked(self):
        plan = _plan(*self.small["separate"])
        methods, receipts, expected = plan
        run = _sweep(plan, len(METHODS))
        self.assertEqual(set(run["median_ns"]), set(METHODS))
        self.assertEqual({len(a) for a in run["samples_ns"].values()}, {len(METHODS)})
        for name, call in methods.items():
            with self.subTest(method=name):
                result = call()
                result[0]["ship0"]["facts"].clear()
                with self.assertRaisesRegex(ValueError, "timed receipt"):
                    _check(name, result, receipts, expected)
