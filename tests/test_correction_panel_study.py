"""Exercise a matched workload, its order balance and the independent peer."""

import shutil
import unittest
from itertools import pairwise, product

from experiments.correction_panel.replay import METHODS, trial
from experiments.correction_panel.study import check, fingerprint, schedule

FROZEN = "3fb0496e477aab3a88dc9a3e13e9b5e071dc8cabc86e9154a8f3a00f0c6bf871"


class CorrectionPanelStudyTests(unittest.TestCase):
    def test_schedule_covers_every_position_and_predecessor(self):
        self.assertEqual(fingerprint(), FROZEN)
        grid = list(product((8, 32), (128, 2048), ("delete", "wal")))
        passes = [schedule(i) for i in range(3)]
        self.assertEqual(len({tuple(p) for p in passes}), 3)
        for i, rows in enumerate(passes):
            self.assertEqual(schedule(i), rows)
            self.assertEqual(len(rows), 32)
            for condition in grid:
                orders = [order for *args, order in rows if tuple(args) == condition]
                self.assertEqual(len(orders), 4)
                for column in zip(*orders, strict=True):
                    self.assertCountEqual(column, METHODS)
                self.assertEqual(len({pair for order in orders for pair in pairwise(order)}), 12)
        for bad in (True, 1.0, -1, 3):
            self.assertRaises(ValueError, schedule, bad)

    def test_no_reads_for_refusal_and_one_packet_for_all_visible_sections(self):
        records, vector = trial(8, 128, "delete", METHODS)
        self.assertIsNone(vector)
        self.assertEqual([row["allowed"] for row in records], [8, 0, 7, 4, 6, 4])
        self.assertEqual([row["costs"]["four"]["shown"] for row in records], [8, 0, 4, 4, 0, 0])
        for record in records:
            costs = record["costs"]
            self.assertEqual(costs["individual"]["bytes"], costs["independent"]["bytes"])
            self.assertEqual(costs["independent"]["shown"], record["allowed"])
            for key, c in costs.items():
                self.assertGreater(c["ns"], 0)
                if c["shown"]:
                    self.assertGreater(c["bytes"], 0)
                    self.assertEqual(c["queries"], 2 if key == "individual" else 4)
                    self.assertEqual(c["loads"], 1)
                else:
                    self.assertEqual((c["queries"], c["loads"], c["bytes"]), (1, 0, 0))

    @unittest.skipUnless(shutil.which("node"), "Node.js peer required")
    def test_permitted_rows_and_interruptions_match_the_frozen_plan(self):
        self.assertEqual(
            check(),
            dict(
                study=FROZEN,
                allowed=320,
                shown=dict(whole=80, four=208, independent=320, individual=320),
                interrupted=36,
                peer=dict(panels=36, answers=608, refused=108, empty=36),
            ),
        )
