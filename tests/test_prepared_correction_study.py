"""Freeze the pairings, scoring rule and the complete peer replay."""

import shutil
import unittest
from itertools import product

from experiments.prepared_correction.study import (
    fingerprint,
    renders_to_repay,
    schedule,
    smoke,
    trial,
)

FROZEN = "10c2fda4f296254d943df3ba33feefd7b75f56268b5dee20ec784096c259a484"


class PreparedStudyTests(unittest.TestCase):
    def test_exact_inputs_and_counterbalanced_pairings(self):
        self.assertEqual(fingerprint(), FROZEN)
        flags = (False, True)
        grid = list(product((8, 128, 512, 2048), flags, ("delete", "wal"), flags))
        schedules = [schedule(i) for i in range(3)]
        self.assertEqual(len({tuple(rows) for rows in schedules}), 3)
        for i, rows in enumerate(schedules):
            self.assertEqual(schedule(i), rows)
            self.assertCountEqual(rows, grid)
        for bad in (-1, True, 3, 1.0):
            self.assertRaises(ValueError, schedule, bad)

    def test_setup_requires_whole_displays_and_a_positive_saving(self):
        fresh = dict(display=[10, 9, 10, 10, 500])
        prepared = dict(setup=15, display=[5, 4, 5, 5, 9])
        self.assertEqual(renders_to_repay(fresh, prepared), 3)
        self.assertEqual(renders_to_repay(fresh, dict(prepared, setup=16)), 4)
        for cost in (10, 11):
            self.assertIsNone(renders_to_repay(fresh, dict(prepared, display=[cost] * 5)))

    def test_roll_forward_both_readers_and_time_cold_and_warm_work_separately(self):
        pair = trial(128, True, "wal", False)
        self.assertEqual((pair["checks"], pair["frame"]), (23, 68))
        self.assertEqual(pair["fresh"]["setup"], 0)
        self.assertEqual(set(pair["diagnostic"]), {"edit", "grants", "counts"})
        for method in ("fresh", "prepared"):
            self.assertEqual(len(pair[method]["display"]), 5)
            self.assertEqual(set(pair[method]), {"display", "setup", "recovery", "reopen"})

    @unittest.skipUnless(shutil.which("node"), "Node.js required for peer replay")
    def test_all_peer_answers_and_refusals(self):
        self.assertEqual(
            smoke(),
            dict(
                study=FROZEN,
                checks=23,
                frame=68,
                peer=dict(sequences=32, displayed=256, withheld=64),
            ),
        )
