"""Replay ordered interruptions. The expected decisions do not come from TurnStore."""

import subprocess
import sys
import unittest

from experiments.turns import benchmark
from premisewire import canonical


class TurnExperimentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.cases = cls.report["details"]

    def test_reproducible_cli_and_control_totals(self):
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.turns", "--details"], timeout=20
        )
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual((self.report["cases"], self.report["eligible"]), (15, 7))
        totals = self.report["methods"]
        self.assertEqual(totals["claim_and_check"], totals["store"])
        for method, row in totals.items():
            copies = 2 if method == "recreated" else 0
            obsolete = 5 if method in ("recreated", "claim") else 0
            self.assertEqual(
                row,
                dict(
                    successful_reads=7,
                    repeat_answers=copies,
                    obsolete_answers=obsolete,
                    duplicate_callbacks=2 * copies,
                    loads=15 + copies,
                    final_checks=14 + copies,
                    fresh_confirmations=4,
                    stale_withheld=2,
                ),
                method,
            )

    def test_only_reconstructed_handles_repeat_callbacks(self):
        for name in ("lost_ack", "competing_copy"):
            for method, row in self.cases[name].items():
                owner, retry = row["attempts"]
                self.assertEqual(owner["answer"], {"receipt_current": True})
                if method == "recreated":
                    self.assertEqual(owner, retry)
                else:
                    self.assertEqual((retry["outcome"], retry["callbacks"]), ("consumed", []))
            self.assertEqual(self.cases[name]["store"]["attempts"][1]["final_state"], "answered")

    def test_closing_before_and_during_a_read(self):
        for reason in ("cancelled", "expired", "revoked", "replaced"):
            for phase in ("before", "during"):
                case = self.cases[f"{reason}_{phase}"]
                for method, row in case.items():
                    original = next(t for t in row["attempts"] if t["turn"] == "first")
                    self.assertEqual(
                        original["callbacks"], [] if phase == "before" else ["load", "latest"]
                    )
                    obsolete = phase == "during" and method in ("recreated", "claim")
                    self.assertEqual(
                        original["answer"], {"receipt_current": True} if obsolete else None
                    )
                    if reason == "replaced":
                        fresh = next(t for t in row["attempts"] if t["turn"] == "fresh")
                        self.assertEqual(fresh["answer"], {"status": "supported"})

    def test_stable_verdict_still_withholds_stale_receipt(self):
        for name in ("updated_before", "updated_during"):
            for row in self.cases[name].values():
                (attempt,) = row["attempts"]
                self.assertEqual((attempt["outcome"], attempt["answer"]), ("superseded", None))

    def test_recovery_requires_explicit_new_turn(self):
        for case, original_state, checks in (
            ("loader_error", "failed", 1),
            ("paused_owner", "replaced", 2),
        ):
            row = self.cases[case]["store"]
            original, fresh = row["attempts"]
            self.assertEqual((original["final_state"], original["answer"]), (original_state, None))
            self.assertEqual((fresh["turn"], fresh["answer"]), ("fresh", {"receipt_current": True}))
            self.assertEqual(
                (row["fresh_confirmations"], row["loads"], row["final_checks"]), (1, 2, checks)
            )
            self.assertEqual(row["duplicate_callbacks"], 0)

    def test_stricter_policy_cost_when_permission_still_covers_the_request(self):
        for method, row in self.report["narrowing"].items():
            extra = int(method == "store")
            self.assertEqual(row["fresh_confirmations"], extra)
            self.assertEqual(row["loads"], 1 + extra)
            self.assertEqual(row["final_checks"], 1 + extra)
            self.assertEqual(row["attempts"][-1]["answer"], {"receipt_current": True})
            if extra:
                self.assertEqual(row["attempts"][0]["outcome"], "revoked")
                self.assertIsNone(row["attempts"][0]["answer"])
