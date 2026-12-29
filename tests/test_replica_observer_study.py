"""Keep the comparisons matched and the stale display probe separate from timing."""

import unittest
from itertools import product

from experiments.replica_observer.replay import trial
from experiments.replica_observer.study import fingerprint, schedule, smoke

FROZEN = "304652bb00e03360414bba0d2e9787ef092b666beb6e6589124fd1bfa9d30928"


class ObserverStudyTests(unittest.TestCase):
    def test_frozen_inputs_and_balanced_passes(self):
        self.assertEqual(fingerprint(), FROZEN)
        expected = list(product((8, 128, 512, 1024, 2048), (False, True), ("delete", "wal")))
        passes = [schedule(i) for i in range(3)]
        self.assertEqual(len({tuple(rows) for rows in passes}), 3)
        for i, rows in enumerate(passes):
            self.assertCountEqual(rows, expected)
            self.assertEqual(rows, schedule(i))

    def test_reject_unplanned_comparisons(self):
        for invalid in (-1, True, 3, 1.0, "0"):
            with self.assertRaises(ValueError):
                schedule(invalid)
        for change in (dict(size=7), dict(size=2049), dict(mode="memory")):
            with self.assertRaises(ValueError):
                trial("observer", **change)
        with self.assertRaises(ValueError):
            trial("unknown")

    def test_receipts_and_lag(self):
        self.assertEqual(
            smoke(),
            dict(
                study=FROZEN,
                synchronized=dict(checks=25, frames=[70, 68], status="conflict"),
                displayed_during_lag=dict(full=False, observer=False, announcement=True),
            ),
        )

    def test_delayed_announcement_with_wal_and_earlier_noise(self):
        for method in ("full", "observer", "announcement"):
            with self.subTest(method=method):
                self.assertIs(
                    trial(method, size=128, late=True, mode="wal", lag=True),
                    method == "announcement",
                )
