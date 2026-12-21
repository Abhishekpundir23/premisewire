"""Compare compressed and raw transfers without pinning one zlib implementation."""

import unittest

from experiments.journal_partial.compression import measure, size


class CompressionTest(unittest.TestCase):
    def test_charge_the_smaller_payload_per_message_and_keep_fallback_cost(self):
        self.assertEqual(size(b""), 0)
        self.assertEqual(size(b"{}"), 2)
        self.assertLess(size(b"repeated" * 100), 800)
        cases = measure()["cases"]
        self.assertEqual(len(cases), 40)
        for left, right in zip(cases[:20], cases[20:], strict=True):
            self.assertEqual(left["text"], "repeated")
            self.assertEqual(right["text"], "varied")
            for key in ("updates", "width", "history", "raw", "would_request"):
                self.assertEqual(left[key], right[key])
            for row in (left, right):
                self.assertLessEqual(row["inline"], row["raw"][0])
                for kind in ("response", "joined_response"):
                    self.assertLessEqual(row["inventory"] + row[kind], row["raw"][1])
                if row["history"] == "fork":
                    self.assertEqual(row["response"], row["inline"])
                    self.assertGreater(row["inventory"], 0)

    def test_same_byte_count_can_reverse_the_preferred_delivery(self):
        rows = [
            row
            for row in measure()["cases"]
            if row["updates"] == 32 and row["width"] == 512 and row["history"] == "one"
        ]
        repeated, varied = rows
        self.assertEqual(repeated["raw"], [16580, 8548])
        self.assertTrue(repeated["would_request"])
        self.assertLess(repeated["inline"], repeated["inventory"] + repeated["response"])
        self.assertGreater(varied["inline"], varied["inventory"] + varied["response"])
