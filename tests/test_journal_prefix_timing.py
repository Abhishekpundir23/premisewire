"""Audit transfers, construction charges and matched processing samples."""

import gzip
import unittest
from itertools import permutations
from statistics import median
from unittest.mock import Mock, patch

from experiments.journal_prefix import timing


class JournalPrefixTiming(unittest.TestCase):
    def test_inventory_crosses_once_and_only_the_response_repeats(self):
        result = timing.sweep(0, "tiny", "ready", False, rounds=1, warmups=0)
        tx = result["transfers"]
        self.assertEqual(tx["list"], tx["prefix"])
        self.assertEqual(tx["inline"]["first"], 36 + 32 * (5 + 16))
        self.assertEqual(tx["prefix"]["inventory"], 81)
        self.assertEqual(tx["prefix"]["frame"], 36 + 32)
        # Audio is supplied locally. Video starts at zero and contributes sixteen rows.
        self.assertEqual(tx["prefix"]["suffix"], 69 + 37 + 5 + 16 * (4 + 16))
        for row in tx.values():
            response = row["frame"] + row["suffix"]
            self.assertEqual(row["first"], row["inventory"] + response)
            self.assertEqual(row["total"], row["inventory"] + 2 * response)

    def test_gzip_choice_and_cache_setup_use_the_same_evidence(self):
        before, end, build = timing.workload(124, "repeated")
        request = before.inventory(build())
        frame, suffix = end.supply(before, request)

        def size(raw):
            return min(len(raw), len(gzip.compress(raw, compresslevel=6, mtime=0)))

        for cache, expected_calls in (("ready", 1), ("build", 2)):
            counted = Mock(wraps=build)
            with patch.object(timing, "workload", return_value=(before, end, counted)):
                result = timing.sweep(124, "repeated", cache, True, rounds=1, warmups=0)
            self.assertEqual(counted.call_count, expected_calls)
            tx = result["transfers"]
            self.assertEqual(tx["inline"]["frame"], size(end.update(before.pin)))
            for method in ("prefix", "list"):
                self.assertEqual(tx[method]["inventory"], size(request))
                self.assertEqual(tx[method]["frame"], size(frame))
                self.assertEqual(tx[method]["suffix"], size(suffix))

    def test_orders_and_medians_include_retry(self):
        row = timing.sweep(0, "varied", "ready", True)
        samples = row["samples"]
        self.assertEqual((timing.WARMUPS, timing.ROUNDS), (2, 6))
        self.assertCountEqual([s["order"] for s in samples], permutations(timing.METHODS))
        for method, summary in row["median_ns"].items():
            for metric, ns in summary.items():
                values = [s["ns"][method][metric] for s in samples]
                self.assertEqual(ns, int(median(values)))
                if method != "prefix":
                    wins = sum(s["ns"]["prefix"][metric] < s["ns"][method][metric] for s in samples)
                    self.assertEqual(row["wins"][method][metric], wins)
            for s in samples:
                times = s["ns"][method]
                for clock in ("wall", "cpu"):
                    self.assertEqual(times["build_" + clock], 0)
                    self.assertEqual(
                        times["first_" + clock] + times["retry_" + clock], times["total_" + clock]
                    )

    def test_delay_margin_uses_paired_differences_and_can_be_negative(self):
        # Median difference is -100 ns. Subtracting the two medians would give zero.
        pairs = [(100, 200), (200, 300), (900, 100)]
        rows = [
            dict(ns=dict(inline=dict(first_wall=a), prefix=dict(first_wall=b))) for a, b in pairs
        ]
        transfers = dict(inline=dict(first=21), prefix=dict(first=11))
        self.assertEqual(
            timing.budget(rows, transfers, "first"), {"10": 7900, "100": 700, "1000": -20}
        )
