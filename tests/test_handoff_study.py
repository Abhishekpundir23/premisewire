"""Check the two-store schedules against independent answers for the release workflow."""

import unittest

from experiments.handoff import _HEADS, benchmark
from experiments.network import _replay


class HandoffStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = benchmark(details=True)
        cls.synchronized = report["synchronized"]
        cls.cases = cls.synchronized["details"]
        cls.lag = report["unpublished"]

    def test_queued_corrections_have_distinct_meanings(self):
        ready, verdict = _replay(_HEADS["ready"][0])
        self.assertEqual(verdict["coord"], "supported")
        for name, status, changed in (
            ("loss", "refuted", {"build"}),
            ("renew", "supported", {"build"}),
            ("unrelated", "supported", {"docs"}),
        ):
            active, result = _replay(_HEADS[name][0])
            self.assertEqual(result["coord"], status)
            self.assertEqual({k for k in active if active[k] != ready[k]}, changed)
        self.assertEqual(_HEADS["outage"], (_HEADS["ready"][0], ("build",)))

    def test_conventional_both_end_checks_and_handoff_match_case_by_case(self):
        self.assertEqual((self.synchronized["cases"], self.synchronized["eligible"]), (13, 10))
        expected_sends = {
            "clean": 1,
            "before_send": 1,
            "recipient_rollback": 2,
            "dropped_ack": 2,
            "sender_rollback": 2,
            "lost_packet_racing_retries": 3,
            "loss_queued": 0,
            "loss_in_flight": 1,
            "loss_after_commit": 1,
            "same_action_queued": 0,
            "unrelated": 1,
            "outage_queued": 1,
            "outage_in_flight": 2,
        }
        self.assertEqual(set(self.cases), set(expected_sends))
        held = {"loss_queued", "loss_in_flight", "same_action_queued"}
        for case, sends in expected_sends.items():
            row = self.cases[case]["handoff"]
            self.assertEqual(row, self.cases[case]["both_checks"], case)
            self.assertEqual(row["notices"], sends, case)
            self.assertEqual(row["writes"], int(case not in held), case)
            self.assertEqual(row["reconciled"], int(case == "loss_after_commit"), case)
            for k in row.keys() - {"notices", "writes", "reconciled"}:
                self.assertEqual(row[k], 0, (case, k))

    def test_loss_and_duplicates_count_real_recipient_commits(self):
        methods = self.synchronized["methods"]
        direct = methods["direct"]
        self.assertEqual(direct["missing_writes"], 3)
        self.assertEqual(direct["unconfirmed_writes"], 3)
        self.assertEqual(direct["missed_eligible"], 5)  # two writes only during an outage
        for case in ("before_send", "recipient_rollback", "lost_packet_racing_retries"):
            self.assertEqual(self.cases[case]["direct"]["writes"], 0)
        for case in ("dropped_ack", "sender_rollback", "loss_after_commit"):
            self.assertEqual(self.cases[case]["direct"]["unconfirmed_writes"], 1)
        retry = methods["blind_retry"]
        self.assertEqual(retry["duplicate_writes"], 4)
        self.assertEqual(retry["stale_writes"], 4)
        self.assertEqual(retry["blocked_writes"], 2)
        self.assertEqual(self.cases["recipient_rollback"]["blind_retry"]["writes"], 1)
        self.assertEqual(self.cases["lost_packet_racing_retries"]["blind_retry"]["writes"], 2)
        keyed = methods["idempotent_retry"]
        self.assertEqual(keyed["duplicate_writes"], 0)
        self.assertEqual(keyed["stale_writes"], 3)
        self.assertEqual(keyed["blocked_writes"], 2)
        self.assertEqual(keyed["missed_eligible"], 2)

    def test_receiver_check_cannot_prevent_stale_emissions(self):
        row = self.synchronized["methods"]["receiver_check"]
        self.assertEqual(row["writes"], 10)
        self.assertEqual(row["stale_writes"] + row["blocked_writes"], 0)
        self.assertEqual(row["stale_notices"], 4)
        self.assertEqual(row["lost_support_notices"], 3)
        self.assertEqual(row["blocked_notices"], 1)
        incident = self.cases["loss_in_flight"]
        self.assertEqual(incident["direct"]["stale_notices"], 0)
        self.assertEqual(incident["direct"]["stale_writes"], 1)
        self.assertEqual(incident["receiver_check"]["stale_notices"], 1)

    def test_unpublished_change_is_invisible_until_after_receipt(self):
        self.assertEqual((self.lag["cases"], self.lag["eligible"]), (1, 0))
        self.assertEqual(len(self.lag["methods"]), 6)
        for method, row in self.lag["methods"].items():
            self.assertEqual(row["notices"], 1, method)
            self.assertEqual(row["stale_notices"], 0, method)
            self.assertEqual(row["writes"], 1, method)
            self.assertEqual(row["lost_support_writes"], 1, method)
            self.assertEqual(row["unconfirmed_writes"], 0, method)
