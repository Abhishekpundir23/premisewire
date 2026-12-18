"""The freshness oracle is evaluated at return, after both scheduled updates."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.exchange import _Meter, _score, benchmark


class ExchangeStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = benchmark(details=True)

    def test_paired_outcomes_and_payload_costs(self):
        self.assertEqual(len(self.result["details"]), self.result["cases"])
        self.assertEqual(self.result["cases"], 15)
        totals = self.result["methods"]
        for method, size in (("json", 111), ("a2a", 243)):
            with self.subTest(method=method):
                trial = totals[method]
                self.assertEqual(
                    trial["messages"], dict(offer=30, probe=37, confirmation=24, receipt=19)
                )
                lengths = dict(offer=size, probe=186, confirmation=269, receipt=114)
                for kind, count in trial["messages"].items():
                    self.assertEqual(trial["sizes"][kind], lengths[kind] * count)
                self.assertEqual(trial["bytes"], sum(trial["sizes"].values()))
                self.assertEqual(trial["arrivals"], 11)
                self.assertEqual(trial["duplicates"], 0)
                self.assertEqual(trial["recovered"], 8)
                self.assertEqual(trial["marker_hits"], 0)
                self.assertEqual(trial["wrong"], 0)
                self.assertEqual(trial["returned"], 10)
                self.assertEqual(trial["withheld"], 20)
                self.assertEqual(trial["withheld_while_aligned"], 3)
                self.assertEqual(trial["stale"], 1)
                self.assertEqual(trial["late_arrivals"], 1)
        direct = totals["direct"]
        self.assertEqual((direct["bytes"], direct["wrong"]), (0, 0))
        self.assertEqual((direct["returned"], direct["withheld"], direct["stale"]), (22, 8, 10))

    def test_replay_reordering_loss_and_one_sided_changes(self):
        for method in ("json", "a2a"):
            rows = {case: outcome[method] for case, outcome in self.result["details"].items()}
            self.assertEqual(rows["old_first"]["receipts"], "01")
            self.assertEqual(rows["old_last"]["receipts"], "10")
            self.assertEqual(rows["offline_once"]["receipts"], "01")
            self.assertEqual(rows["offline_after_commit"]["receipts"], "11")
            self.assertEqual(rows["offline_after_commit"]["reads"], "00")
            self.assertEqual(rows["replayed_confirmation"]["reads"], "01")
            self.assertEqual(rows["receiver_changed_during_accept"]["arrivals"], 0)
            self.assertEqual(rows["receiver_changed_during_read"]["reads"], "00")
            self.assertEqual(rows["source_changed_during_read"]["reads"], "10")
            self.assertEqual(rows["source_changed_during_accept"]["late_arrivals"], 1)
            self.assertEqual(rows["source_revoked_before"]["arrivals"], 0)
            self.assertEqual(rows["source_revoked_after"]["arrivals"], 1)
            self.assertEqual(rows["source_revoked_after"]["reads"], "00")

    def test_withdrawal_must_arrive_in_time(self):
        for method, totals in self.result["withdrawals"].items():
            with self.subTest(method=method):
                self.assertEqual(totals["before_accept"]["control"]["late_arrivals"], 1)
                early = totals["before_accept"]["notice"]
                self.assertEqual((early["arrivals"], early["recovered"]), (0, 0))
                for schedule in ("before_read", "after_read"):
                    self.assertEqual(totals[schedule]["control"]["reads"], "10")
                    self.assertEqual(totals[schedule]["notice"]["recovered"], 1)
                self.assertEqual(totals["before_read"]["notice"]["stale"], 0)
                self.assertEqual(totals["after_read"]["notice"]["stale"], 1)
                for case in totals.values():
                    self.assertEqual(case["notice"]["sizes"]["withdrawal"], 116)
                    self.assertEqual(case["notice"]["sizes"]["withdrawn"], 115)

    def test_prior_handoff_replays_an_in_flight_notice(self):
        for case, outcome in self.result["handoff"].items():
            written = case != "both_updated"
            self.assertEqual(outcome["writes"], int(written))
            self.assertIs(outcome["pending"], not written)
            self.assertEqual(outcome["notice_bytes"], 516)
            self.assertEqual(outcome["receipt_bytes"], 302 if written else 0)

    def test_positive_controls_for_wrong_content_and_private_markers(self):
        self.assertEqual(_score([[{"after": 0}]], "1")["wrong"], 1)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pending"
            path.write_bytes(b'[{"ticket":"example-ticket"}]')
            meter = _Meter(None, dict(database=Path(tmp) / "desk", pending=path))
            for payload in (b"supported", b"example-ticket", b"mira", b"false"):
                meter._record("confirmation", payload)
            self.assertEqual(meter.exposed, 4)
