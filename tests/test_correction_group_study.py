"""Keep the single-publication comparison reproducible across Python and Node.js."""

import shutil
import unittest
from itertools import product

from experiments.correction_group.study import check, fingerprint, schedule, trial

FROZEN = "4239d61d116e2bf35b8fc7958fb17a44c1282fc7d8dbc10ed03da5984209b1f2"


class CorrectionGroupStudyTests(unittest.TestCase):
    def test_study_inputs_and_pair_order(self):
        self.assertEqual(fingerprint(), FROZEN)
        grid = list(product((2, 8, 32), (128, 2048), ("delete", "wal"), (False, True)))
        passes = [schedule(i) for i in range(3)]
        self.assertEqual(len({tuple(order) for order in passes}), 3)
        for i, order in enumerate(passes):
            self.assertEqual(order, schedule(i))
            self.assertCountEqual(order, grid)
        for invalid in (True, 1.0, 3, -1):
            self.assertRaises(ValueError, schedule, invalid)

    def test_recovery_includes_the_session_load_and_each_probe_withholds_the_group(self):
        row, vector = trial(8, 128, "delete", False)
        self.assertIsNone(vector)
        self.assertEqual((row["refused"], row["hidden"], row["frame"]), (4, 7, 62))
        for name, cost in row["costs"].items():
            recovery = int(name == "recover")
            self.assertEqual(cost["group"]["loads"], 1 + recovery)
            self.assertEqual(cost["individual"]["loads"], 8 + recovery)
            self.assertEqual(cost["individual"]["fetches"], recovery)
            self.assertEqual(cost["group"]["fetches"], recovery)

    @unittest.skipUnless(shutil.which("node"), "Node.js required for peer replay")
    def test_python_groups_match_independently_reconstructed_node_answers(self):
        self.assertEqual(
            check(),
            dict(
                study=FROZEN,
                peer=dict(groups=6, answers=84, refused=18),
                publication_changes=3,
            ),
        )
