"""Compare receiver authority, input costs and balanced repeated samples."""

import unittest
from collections import Counter
from hashlib import sha256
from itertools import pairwise, permutations
from statistics import median

from experiments.journal_cache import FINDING, study, venue
from experiments.journal_cache.timing import (
    METHODS,
    ORDERS,
    ROUNDS,
    WARMUPS,
    costs,
    sweep,
    workload,
)
from premisewire import canonical


class JournalCacheStudyTests(unittest.TestCase):
    def test_only_the_ushers_grouping_determines_a_return(self):
        result = study()
        rows = result["cases"]
        self.assertEqual(len(rows), 9)
        self.assertEqual(len({r["sha256"] for r in rows}), 3)
        for history, finding in FINDING.items():
            group = [r for r in rows if r["usher"] == history]
            self.assertEqual({r["box"] for r in group}, set(FINDING))
            self.assertEqual({r["returned"] for r in group}, {finding})
            self.assertEqual(len({r["sha256"] for r in group}), 1)
            for row in group:
                refused = row["refused_per_phase"]
                self.assertEqual(refused["list"], refused["checked"])
                self.assertEqual(
                    set(refused["checked"]) - set(refused["inline"]),
                    {"old", "new", "missing", "unused", "policy"},
                )
        digest = sha256((canonical(result) + "\n").encode()).hexdigest()
        self.assertEqual(digest, "1a11411d1ad22d39123f6b50798bea3702a8a1fd7aa078ad700627d2a334803a")

    def test_alternate_writer_order_and_saves_preserve_the_event_set(self):
        histories = [venue(desk, s, 4) for desk in ("usher", "box") for s in FINDING]
        self.assertEqual(len({v.pin for v in histories}), 6)
        self.assertEqual(len({v.snapshot for v in histories}), 1)
        self.assertEqual(len({v.events for v in histories}), 2)
        self.assertEqual(len({frozenset(v.events) for v in histories}), 1)

    def test_include_provisioning_and_count_just_the_receiver_retry(self):
        for size in (0, 2044):
            _, keys, initial, records = workload(size)
            self.assertEqual(len(keys[-1].events), size + 4)
            # Five full frames. Each carries a 36-byte header, five control
            # and length bytes, and a nine-byte ASCII evidence string.
            self.assertEqual(
                costs(initial, records),
                dict(inline=250, list=185, checked=185, build=185 + 36 + 14 * size + 4 * 50),
            )
            self.assertTrue(all(d.source.receiver != keys[-1].receiver for d in records))

    def test_balance_and_median_accounting(self):
        self.assertEqual((ROUNDS, WARMUPS), (12, 2))
        self.assertCountEqual(
            [pair for order in ORDERS for pair in pairwise(order)], permutations(METHODS, 2)
        )
        result = sweep(0, rounds=4, warmups=0)
        samples = result["samples"]
        for position in range(4):
            self.assertEqual(Counter(row["order"][position] for row in samples), Counter(METHODS))
        for method in METHODS:
            times = [s["ns"][method] for s in samples]
            for field, value in result["median_ns"][method].items():
                self.assertEqual(value, int(median(t[field] for t in times)))
            for t in times:
                subtotal = sum(t[k] for k in ("initial", "updates", "enter", "writes", "retry"))
                self.assertGreaterEqual(t["stream"], subtotal)
                if method != "build":
                    self.assertEqual((t["initial"], t["updates"]), (0, 0))
            for other, wins in result["wins"].get(method, {}).items():
                self.assertEqual(
                    wins,
                    sum(
                        row["ns"][method]["stream"] < row["ns"][other]["stream"] for row in samples
                    ),
                )
