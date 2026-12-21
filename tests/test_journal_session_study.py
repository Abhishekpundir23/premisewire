"""Coverage and timing accounting for the durable reviewer comparison."""

import unittest
from collections import Counter
from hashlib import sha256
from statistics import median

from experiments.journal_session import check, fixtures, study
from experiments.journal_session.timing import ORDERS, ROUNDS, SIZES, WARMUPS, prepare, sweep
from premisewire import canonical


class JournalSessionStudyTests(unittest.TestCase):
    def test_both_encodings_preserve_the_hold_and_the_later_correction(self):
        result = study()
        rows = result["cases"]
        self.assertEqual(len(rows), 6)
        for history, finding in (("separate", "yes"), ("atomic", "no"), ("gap", "unknown")):
            left, right = (r for r in rows if r["history"] == history)
            self.assertEqual({left["cached"], right["cached"]}, {False, True})
            self.assertEqual(left["report_sha256"], right["report_sha256"])
            for row in (left, right):
                self.assertEqual(row["deliveries_per_method"], 4)
                self.assertEqual((row["held"], row["returned"]), (finding, finding))
                self.assertEqual(row["proof_change"], "yes")
                self.assertEqual((row["disputed"], row["restored"]), ("unknown", "supported"))
        digest = sha256((canonical(result) + "\n").encode()).hexdigest()
        self.assertEqual(digest, "df8d1e4cebaf4af64b0bbd2a11f4570a595a3fc6e9864b83de9f0685bc0b448e")

    def test_comparison_refuses_same_events_with_other_grouping(self):
        key = fixtures("separate")[1][-1]
        for history in ("atomic", "gap"):
            other = fixtures(history)[1][-1]
            self.assertEqual(key.events, other.events)
            self.assertEqual(key.snapshot, other.snapshot)
            with self.assertRaisesRegex(ValueError, "saved history"):
                check(other, key)

    def test_final_retry_keeps_the_original_frame(self):
        self.assertEqual(SIZES, (0, 12, 124, 508, 1020, 2044))
        for cached in (True, False):
            _, keys, calls = prepare(SIZES[-1], cached)
            self.assertEqual(len(keys[-1].events), 2048)
            self.assertEqual(calls[-2][1:], calls[-1][1:])
            self.assertEqual(calls[-1][0], keys[-1].pin)
            self.assertEqual(calls[-2][0], keys[-2].pin)
            self.assertEqual(calls[-1][3], keys[-1].events if cached else None)

    def test_balanced_cost_samples_without_assuming_a_winner(self):
        self.assertEqual((WARMUPS, ROUNDS), (2, 12))
        result = sweep(0, True)
        samples = result["samples"]
        orders = Counter(s["order"] for s in samples)
        self.assertEqual(orders, dict.fromkeys(ORDERS, 2))
        for method, medians in result["median_ns"].items():
            times = [s["ns"][method] for s in samples]
            for field, value in medians.items():
                self.assertEqual(value, int(median(t[field] for t in times)))
            for t in times:
                self.assertEqual(
                    t["writes"], sum(t[k] for k in ("first", "second", "third", "fourth"))
                )
                total = sum(t[k] for k in ("enter", "writes", "retry", "close"))
                self.assertGreaterEqual(t["stream"], total)
            if method != "ordinary":
                wins = sum(
                    s["ns"][method]["stream"] < s["ns"]["ordinary"]["stream"] for s in samples
                )
                self.assertEqual(result["wins"][method], wins)
