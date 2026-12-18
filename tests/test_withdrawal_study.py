"""Check delivery separately from read outcomes after the issuing worker exits."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.withdrawals import _Case, _desk, _queue, _trial, benchmark
from premisewire import canonical
from premisewire.protocol import decode


class WithdrawalStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = benchmark(details=True)
        cls.rows = cls.results["details"]

    def test_independent_sql_app_matches_every_durable_outcome(self):
        self.assertEqual(self.results["peers"], ["qa", "pack", "release"])
        self.assertEqual(len(self.rows), self.results["cases"])
        self.assertEqual(len(self.rows), 12)
        self.assertEqual(decode(canonical(self.results)), self.results)
        for name, methods in self.rows.items():
            with self.subTest(name=name):
                self.assertEqual(methods["app"], methods["outbox"])
                for row in methods.values():
                    self.assertEqual(row["notices"], len(row["sent"]))
                    self.assertEqual(row["unnecessary"], 0)
                    self.assertEqual(row["withheld_current"], 0)
                    self.assertEqual(row["control_bytes"], row["notices"] * 116 + row["acks"] * 115)
                    self.assertEqual(
                        row["read_bytes"], row["probes"] * 186 + row["confirmations"] * 269
                    )

    def test_delivery_cutoff_and_message_budget(self):
        for method, row in self.results["methods"].items():
            with self.subTest(method=method):
                self.assertEqual((row["known_affected"], row["unseen_affected"]), (22, 2))
                self.assertEqual(row["unseen_stale"], 4)
                self.assertEqual(row["returned"] - row["stale"] - row["unseen_stale"], 24)
                if method == "probe":
                    self.assertEqual((row["missed"], row["stale"], row["messages"]), (22, 7, 0))
                    self.assertEqual((row["probes"], row["confirmations"]), (72, 35))
                else:
                    self.assertEqual((row["missed"], row["stale"], row["messages"]), (1, 2, 49))
                    self.assertEqual((row["probes"], row["confirmations"]), (36, 35))
                    self.assertEqual((row["notices"], row["acks"], row["retries"]), (26, 23, 4))
                    self.assertEqual((row["rejected"], row["unresolved"]), (1, 1))

    def test_selective_correction_includes_a_neighbor_and_skips_a_disjoint_task(self):
        rows = self.rows
        for method in ("app", "outbox"):
            self.assertEqual(rows["unchanged"][method]["withdrawn"], "000")
            self.assertEqual(rows["restart"][method]["withdrawn"], "110")
            self.assertEqual(rows["restart"][method]["sent"], ["qa", "pack"])
            for name in ("confirmed", "published"):
                self.assertEqual(rows[name][method]["withdrawn"], "111")
                self.assertEqual(rows[name][method]["first"], "000")
        # Probe refused the two stale reads without a withdrawal on either desk.
        self.assertEqual(rows["restart"]["probe"]["first"], "001")
        self.assertEqual(rows["restart"]["probe"]["withdrawn"], "000")

    def test_retry_only_the_unfinished_route(self):
        rows = {key: outcome["outbox"] for key, outcome in self.rows.items()}
        for name in ("lost_ack", "lost_notice", "misrouted"):
            self.assertEqual(rows[name]["sent"], ["qa", "pack", "qa"])
            self.assertEqual(rows[name]["accepted"], ["pack", "qa"])
            self.assertEqual(rows[name]["withdrawn"], "110")
        self.assertEqual(rows["lost_ack"]["acks"], 3)
        self.assertEqual(rows["lost_notice"]["acks"], 2)
        self.assertEqual(rows["misrouted"]["rejected"], 1)
        self.assertEqual(rows["reordered"]["sent"], ["qa", "pack"])
        self.assertEqual(rows["reordered"]["accepted"], ["pack", "qa"])

    def test_late_delivery_and_unseen_permission_change(self):
        rows = self.rows
        for name in ("in_flight", "late", "partition"):
            self.assertEqual(rows[name]["probe"]["first"], "101")
            self.assertEqual(rows[name]["outbox"]["second"], "001")
        self.assertEqual(rows["in_flight"]["outbox"]["first"], "001")
        self.assertEqual(rows["late"]["outbox"]["first"], "101")
        self.assertEqual(rows["late"]["outbox"]["withdrawn"], "110")
        self.assertEqual(rows["partition"]["outbox"]["first"], "101")
        self.assertEqual(rows["partition"]["outbox"]["withdrawn"], "010")
        for row in rows["unseen"].values():
            self.assertFalse(row["known"])
            self.assertEqual((row["first"], row["second"], row["withdrawn"]), ("111", "111", "000"))
            self.assertEqual((row["stale"], row["unseen_stale"], row["missed"]), (0, 4, 0))

    def test_reconnect_after_cutoff(self):
        # A third attempt is outside the two-pass message and freshness totals.
        for method in ("app", "outbox"):
            with self.subTest(method=method), TemporaryDirectory() as tmp:
                root = Path(tmp) / "trial"
                row = _trial(root, method, _Case("partition", "revoke", "110", "during"))
                self.assertEqual(row["unresolved"], 1)
                source = root / "producer"
                (job,) = _queue(method, source).pending()
                self.assertEqual(job["recipient"], "qa")
                desk = _desk(root / "qa", "qa")
                ack = desk.withdraw(job["request"], job["notice"])
                queue = _queue(method, source)
                self.assertTrue(queue.acknowledge(job["sequence"], ack, recipient="qa"))
                self.assertFalse(queue.acknowledge(job["sequence"], ack, recipient="qa"))
                self.assertEqual(_queue(method, source).pending(), [])
