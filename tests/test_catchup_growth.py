"""Keep the timing, evidence and retry workload of the scaling comparison honest."""

import unittest
from dataclasses import replace
from itertools import count
from unittest.mock import patch

from experiments.catchup import growth


class Growth(unittest.TestCase):
    def test_same_endpoints_and_different_transition_counts(self):
        self.assertEqual(growth.WIDTHS, (2, 8, 16, 32))
        with patch.object(growth, "WIDTHS", (2, 8)):
            report = growth.study()
        self.assertEqual(report["windows"], 4)
        self.assertEqual(report["notes"], 4)
        rows = report["rows"]
        for shared, growing in zip(rows[::2], rows[1::2], strict=True):
            n = shared["decisions"]
            self.assertEqual((shared["mode"], growing["mode"]), ("shared", "growing"))
            for row, changes in ((shared, 1), (growing, n)):
                self.assertNotIn("timing", row)
                self.assertEqual(row["revision"], n + 1)
                self.assertEqual(row["pending"], 4)
                self.assertEqual(
                    row["updates"], dict(review=1, release=changes, citation=1, recovery=changes)
                )
                separate, one = row["sequential"], row["catchup"]
                self.assertEqual(separate["distinct_feeds"], changes)
                self.assertEqual(one["distinct_feeds"], 1)
                self.assertEqual(separate["stamp"], 32 * n)
                self.assertEqual(one["stamp"], 32 * n)
                self.assertEqual(separate["retained"], one["retained"])
                self.assertLess(one["authority"], separate["authority"])
                self.assertLess(one["delta"], one["feed"])
                self.assertEqual(one["cached_feed"], one["feed"])
            repeated = shared["sequential"]
            self.assertEqual(repeated["feed"], n * repeated["cached_feed"])
            self.assertEqual(repeated["cached_feed"], growing["catchup"]["feed"])
            self.assertEqual(repeated["delta"], growing["catchup"]["delta"])
            distinct = growing["sequential"]
            self.assertEqual(distinct["cached_feed"], distinct["feed"])
            self.assertLess(distinct["delta"], distinct["feed"])
            self.assertGreater(distinct["delta"], growing["catchup"]["delta"])

    def test_delta_and_cache_bytes_require_actual_reconstruction(self):
        steps = list(growth._steps(growth._timeline(2), growth._tables()))
        first, mid, last = steps
        with (
            patch.object(growth, "restore_feed", return_value=first.feed),
            self.assertRaisesRegex(ValueError, "reconstructed"),
        ):
            growth._transfers(first.feed, [mid, last])
        false_hit = replace(last, feed=dict(last.feed, digest=mid.feed["digest"]))
        with self.assertRaisesRegex(ValueError, "cache hit"):
            growth._transfers(first.feed, [mid, false_hit])

    def test_alternating_order_over_three_timed_sweeps(self):
        with (
            patch.object(growth, "WIDTHS", (2,)),
            patch.object(growth, "_run", wraps=growth._run) as calls,
            patch.object(growth, "perf_counter_ns", count(step=7).__next__),
            patch.object(growth, "process_time_ns", count(step=3).__next__),
        ):
            result = growth.study(measure=True)
        self.assertEqual(calls.call_count, 8)
        self.assertEqual(
            [c.kwargs["reverse"] for c in calls.call_args_list[2:]],
            [True, False, False, True, True, False],
        )
        for row in result["rows"]:
            self.assertEqual(
                row["timing"],
                dict(
                    repeats=3,
                    wall_ns=dict(sequential=7, catchup=7),
                    cpu_ns=dict(sequential=3, catchup=3),
                ),
            )

    def test_reject_storage_disagreement_even_when_answers_match(self):
        with (
            patch.object(growth, "WIDTHS", (2,)),
            patch.object(growth, "_snapshot", side_effect=[("old",), ("new",)]),
            self.assertRaisesRegex(ValueError, "stored state"),
        ):
            growth.study()
