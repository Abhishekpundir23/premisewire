"""Cost measurements depend on the machine. The evidence and request sizes do not."""

import unittest

from experiments.renewals.cost import measure, table


class ReceiverCost(unittest.TestCase):
    def test_all_publication_paths_have_the_same_target(self):
        data = measure(1)
        self.assertEqual(len(data["trials"]), 15)
        self.assertEqual(len(list(table(data))), 15)
        for i in range(0, 15, 3):
            full, delta, patch = data["trials"][i : i + 3]
            self.assertEqual(full["request"], 0)
            self.assertEqual(delta["request"], patch["request"])
            self.assertGreater(patch["request"], 0)
            self.assertLess(patch["response"], delta["response"])
            self.assertLess(delta["response"], full["response"])
            for row in (full, delta, patch):
                self.assertGreater(row["compressed_response"], 0)
                self.assertGreaterEqual(row["send_ns"], 0)
                self.assertGreaterEqual(row["receive_ns"], 0)
        self.assertEqual(patch["changes"], 0)

    def test_round_limit(self):
        for rounds in (0, -1, True, 101):
            with self.assertRaises(ValueError):
                measure(rounds)
