"""Check recovery independently from the ability to read the result."""

import os
import unittest

from experiments.delivery import benchmark


class DeliveryStudy(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX file checkpoints")
    def test_interrupted_local_arrivals(self):
        report = benchmark(details=True)
        self.assertNotIn("timing", report)
        self.assertEqual(report["cases"], 12)
        clean = dict(lost_valid=0, stale_writes=0, wrong_reads=0, valid_withheld=0)
        durable = dict(**clean, due=8, writes=8, recovered_ack=5, duplicates=0, readable=4)
        direct = dict(**clean, due=10, writes=15, duplicates=5, readable=7)
        self.assertEqual(report["methods"], dict(delivery=durable, outbox=durable, direct=direct))
        for method, total in (("delivery", 12), ("outbox", 20), ("direct", 0)):
            self.assertEqual(
                report["stored"][method],
                dict(
                    rows=total,
                    route_rows=12 if total else 0,
                    answer_rows=0,
                    ticket_rows=0,
                    ref_rows=0,
                ),
            )

        rows = report["details"]
        self.assertEqual(
            {name for name, row in rows.items() if row["direct"]["duplicates"]},
            {"lost_reply", "missing_draft", "draft_restored", "deleted_late", "wrong_order"},
        )
        for name, row in rows.items():
            with self.subTest(name=name):
                self.assertEqual(row["delivery"], row["outbox"])
                outcome = row["delivery"]
                if name in ("revoked_early", "rerun_early"):
                    for attempt in row.values():
                        self.assertEqual((attempt["writes"], attempt["readable"]), (0, 0))
                if name in ("revoked_late", "rerun_late", "confirmed_late", "deleted_late"):
                    self.assertEqual(outcome["recovered_ack"], 1)
                    self.assertEqual(outcome["readable"], 0)
                    self.assertEqual(row["direct"]["readable"], int(name == "deleted_late"))
                if name in ("missing_draft", "wrong_order"):
                    self.assertEqual((outcome["writes"], row["direct"]["readable"]), (0, 1))
                if name in ("feed_restored", "draft_restored", "restart_before_send"):
                    self.assertEqual((outcome["readable"], outcome["recovered_ack"]), (1, 0))

        acknowledged = dict(writes=1, pending=False)
        self.assertEqual(
            report["handoff"],
            dict(
                loss_early=dict(writes=0, pending=True),
                loss_late=acknowledged,
                lost_reply=acknowledged,
            ),
        )
