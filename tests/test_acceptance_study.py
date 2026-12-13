"""Verify the acceptance experiment against the order of actual publications."""

import unittest

from experiments.acceptance import benchmark


class AcceptanceStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.methods = cls.report["methods"]
        cls.rows = cls.report["details"]

    def test_authority_and_conventional_transaction_agree_on_every_schedule(self):
        self.assertEqual(self.report["cases"], 25)
        self.assertEqual(self.report["eligible_initially"], 16)
        self.assertEqual(self.report["eligible_ever"], 19)
        self.assertNotIn("median_recovery_us", self.report)
        self.assertEqual(self.methods["premisewire"], self.methods["atomic_sql"])
        for name, row in self.rows.items():
            self.assertEqual(row["premisewire"], row["atomic_sql"], name)
        atomic = self.methods["premisewire"]
        self.assertEqual(atomic["writes"], 19)
        self.assertEqual(atomic["invalid_writes"], 0)
        self.assertEqual(atomic["lost_eligible"], 0)

    def test_second_read_moves_but_does_not_close_the_gap(self):
        def expected(method, phase, *outcomes):
            if method == "revision_cas" and phase != "before":
                return ["changed", *outcomes]
            return list(outcomes)

        # Both independent writes miss a correction just after the second slot.
        for phase, wrong in (
            ("before", set()),
            ("between", {"one_read"}),
            ("after", {"one_read", "two_reads"}),
        ):
            for change in ("loss", "replacement"):
                for method, trace in self.rows[f"{change}_{phase}"].items():
                    self.assertEqual(trace["expected"], "lost" if change == "loss" else "renewed")
                    if method in wrong:
                        self.assertEqual(trace["writes_at"], [2])
                        self.assertEqual(trace["archived_revision"], 1)
                    else:
                        self.assertEqual(trace["decisions"], expected(method, phase, "stale"))
                        self.assertEqual(trace["archives"], [])
            for method, trace in self.rows[f"outage_{phase}"].items():
                if method in wrong:
                    self.assertEqual(trace["writes_at"], [2])
                else:
                    self.assertEqual(
                        trace["decisions"], expected(method, phase, "blocked", "recorded")
                    )
                    self.assertEqual(trace["writes_at"], [3])
            for change in ("unrelated", "note"):
                for method, trace in self.rows[f"{change}_{phase}"].items():
                    self.assertEqual(trace["decisions"], expected(method, phase, "recorded"))
                    self.assertEqual(trace["writes_at"], [2])

    def test_revision_compare_and_swap_retries_before_the_next_publication(self):
        cas = self.methods["revision_cas"]
        self.assertEqual(cas["revision_conflicts"], 12)
        self.assertEqual(cas["needless_retries"], 6)
        self.assertEqual(cas["invalid_writes"], 0)
        self.assertEqual(cas["lost_eligible"], 0)
        # Five changes in two slots and two restorations. The remaining
        # outcomes and the actual commit revisions must match the atomic arm.
        for name, row in self.rows.items():
            trace = row["revision_cas"]
            atomic = row["atomic_sql"]
            prefix = ["changed"] if name.endswith(("_between", "_after")) else []
            self.assertEqual(trace, atomic | {"decisions": prefix + atomic["decisions"]}, name)
        self.assertEqual(
            self.rows["outage_after"]["revision_cas"]["decisions"],
            ["changed", "blocked", "recorded"],
        )

    def test_early_blocked_writes_consume_the_unique_key(self):
        for method, exposed in (("one_read", 2), ("two_reads", 1)):
            row = self.methods[method]
            self.assertEqual(row["stale_writes"], exposed * 2)
            self.assertEqual(row["blocked_writes"], exposed)
            self.assertEqual(row["invalid_writes"], exposed * 3)
            self.assertEqual(row["lost_eligible"], exposed)
        for method, retries in (("one_read", 2), ("two_reads", 1), ("premisewire", 0)):
            self.assertEqual(self.methods[method]["needless_retries"], retries)
            for name in ("restored_between", "restored_after"):
                self.assertEqual(self.rows[name][method]["writes_at"], [3])

    def test_archive_keeps_a_past_acceptance_when_support_is_later_lost(self):
        for method in self.methods:
            for name in (
                "corrected_after_commit",
                "corrected_after_dropped_decision",
                "corrected_before_dropped_archive_ack",
            ):
                trace = self.rows[name][method]
                self.assertEqual(trace["writes_at"], [1])
                self.assertEqual(trace["archived_revision"], 1)
                self.assertEqual(trace["head_at_archive"], 2)
            self.assertEqual(self.methods[method]["historical_archives"], 3)

    def test_response_loss_and_restarts_never_create_a_second_effect(self):
        for method, totals in self.methods.items():
            for metric in (
                "lost_archives",
                "duplicate_writes",
                "duplicate_archives",
                "unconfirmed",
            ):
                self.assertEqual(totals[metric], 0, (method, metric))
            self.assertEqual(totals["writes"], totals["archive_writes"])
            self.assertEqual(totals["decision_retries"], 18 if method == "revision_cas" else 6)
            self.assertEqual(totals["archive_retries"], 2)
            self.assertEqual(totals["duplicate_submissions"], 1)
            self.assertEqual(
                self.rows["authority_unreachable"][method]["decisions"], ["unreachable", "recorded"]
            )
            for name in (
                "duplicate_submission",
                "dropped_decision",
                "corrected_after_dropped_decision",
            ):
                self.assertEqual(self.rows[name][method]["decisions"], ["recorded", "duplicate"])
            for name in ("dropped_archive_ack", "corrected_before_dropped_archive_ack"):
                self.assertEqual(self.rows[name][method]["archives"], ["archived", "duplicate"])

    def test_logical_exchanges_include_failed_attempt_and_recovery(self):
        # The first unavailable call lands on the read for the detached
        # methods and on the submission for either atomic implementation.
        for method, reads, submissions, archives in (
            ("one_read", 32, 31, 25),
            ("two_reads", 63, 31, 23),
            ("revision_cas", 44, 43, 21),
            ("atomic_sql", 0, 32, 21),
            ("premisewire", 0, 32, 21),
        ):
            row = self.methods[method]
            self.assertEqual(
                (row["reads"], row["submissions"], row["archive_calls"]),
                (reads, submissions, archives),
            )
            self.assertEqual(row["round_trips"], reads + submissions + archives)
