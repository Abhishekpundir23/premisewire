"""The two readers must reproduce the same display across a live socket."""

import os
import shutil
import socket
import unittest

from experiments.build_worker.__main__ import study


@unittest.skipUnless(
    os.name == "posix" and hasattr(socket, "AF_UNIX") and shutil.which("node"),
    "requires Unix sockets and Node.js 22+",
)
class BuildWorkerStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = study()

    def test_verified_refreshes_are_independent_of_fresh_nonces(self):
        self.assertEqual((self.results["trials"], self.results["verified"]), (10, 13))
        self.assertEqual(
            self.results["packet_digest"],
            "f3e2e705ff8d41e3b5502c390d1e31400a3b5abcee58f67e7f618ecb69418036",
        )

    def test_cache_loses_corrections_and_cannot_detect_a_missing_or_swapped_worker(self):
        for method, expected in (
            ("direct", (4, 0, 6, 0)),
            ("worker", (4, 0, 6, 0)),
            ("cache", (1, 3, 4, 2)),
        ):
            actual = self.results[method]
            self.assertEqual(actual["reader_reads"], 20)
            self.assertEqual(
                (actual["correct"], actual["missed"], actual["withheld"], actual["unsupported"]),
                expected,
            )
        self.assertEqual(self.results["cache"]["cache_hits"], 5)
        self.assertEqual(self.results["direct"]["journal_attempts"], 8)

    def test_bytes_include_the_late_change_and_known_gap_without_the_journal_name(self):
        actual = self.results["worker"]
        self.assertEqual((actual["requests"], actual["journal_attempts"]), (8, 8))
        self.assertEqual(actual["worker_reads"], 16)
        self.assertEqual(actual["position_pairs"], 5)
        self.assertEqual(actual["private_values"], 0)
        self.assertEqual(actual["request_bytes"], 8 * 191)
        self.assertEqual(actual["reply_bytes"], 4 * 135 + 141)

    def test_control_only_one_replayed_response_crosses_the_channel(self):
        actual = self.results["controls"]
        self.assertEqual((actual["withheld"], actual["unsupported"]), (3, 0))
        self.assertEqual((actual["requests"], actual["journal_attempts"]), (3, 2))
        self.assertEqual((actual["reader_reads"], actual["worker_reads"]), (6, 5))
        self.assertEqual((actual["position_pairs"], actual["private_values"]), (1, 0))
        self.assertEqual((actual["request_bytes"], actual["reply_bytes"]), (3 * 191, 135))
