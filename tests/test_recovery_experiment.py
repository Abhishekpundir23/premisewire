"""Independent traffic and state checks for the offline recovery exercise."""

import unittest

from experiments.recovery import benchmark


class RecoveryExperimentTest(unittest.TestCase):
    def test_retries_are_counted_and_every_strategy_converges(self):
        rounds, batch = 2, 2
        rows = benchmark(rounds, batch, repeats=1)
        self.assertEqual(len(rows), 3)
        self.assertEqual(len({r["digest"] for r in rows}), 1)
        for row in rows:
            with self.subTest(strategy=row["strategy"]):
                self.assertEqual(row["events"], 5 + 2 * rounds * batch)
                # Initial pair, duplicate, normal batches, retry after lost ACK,
                # dropped correction, concurrent review and correction retry.
                self.assertEqual(row["frames"], 7 + 2 * rounds)
                self.assertEqual(row["acks"], row["frames"] - 1)
                ack_size = 2 if row["strategy"] == "Lean append" else 32
                self.assertEqual(row["reverse"], row["acks"] * ack_size)
                self.assertEqual(row["bytes"], row["forward"] + row["reverse"])
                self.assertGreater(row["extra_forward"], 0)
                self.assertTrue(row["before"]["current"])
                self.assertEqual(row["before"]["status"], "supported")
                self.assertFalse(row["after"]["current"])
                self.assertEqual(row["after"]["status"], "refuted")
                self.assertEqual(row["after"]["added"], ["ci:7"])
                self.assertEqual(row["after"]["withdrawn"], ["ci:1"])

        delta, full, lean = rows
        self.assertEqual(delta["reverse"], full["reverse"])
        # Equal row costs. Each 5-byte group gets a 69-byte PWB1 header,
        # a 20-byte delivery envelope and, except the first three, a prefix.
        framing = 69 + 20
        self.assertEqual(
            delta["forward"] - lean["forward"],
            framing * delta["frames"] + 32 * (delta["frames"] - 3),
        )
        self.assertEqual(delta["extra_forward"] - lean["extra_forward"], 3 * framing + 2 * 32)

    def test_invalid_schedule_rejected_before_opening_a_replica(self):
        for args in ((0, 1, 1), (1, 0, 1), (1, 1, 0), (1022, 1, 1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                benchmark(*args)
