"""Synthetic release histories, explicit answer key and disagreement counts."""

import unittest
from collections import defaultdict

from experiments.pilot import benchmark
from premisewire.pilot import freeze_pilot, replay_pilot_case
from premisewire.pilot_demo import demo_plan


class PilotDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = freeze_pilot(demo_plan())
        cls.study = benchmark(details=True)
        cls.scopes = cls.study["scopes"]

    def replay(self, case_id):
        return replay_pilot_case(self.frozen, case_id, expected=self.study["pilot"])

    def test_linked_pairs_and_distinct_job_ids(self):
        plan = demo_plan()
        self.assertEqual(plan, self.frozen["plan"])
        histories = defaultdict(list)
        identities = {}
        for case in plan["cases"]:
            self.assertEqual(set(case), {"id", "sha", "run_id", "before", "after"})
            if self.frozen["assignments"][case["id"]]["reason"] is None:
                histories[case["run_id"]].append(case)
            for observation in (case["before"], case["after"]):
                for name, job in observation["jobs"].items():
                    if job["id"] is not None:
                        owner = (case["run_id"], observation["attempt"], name)
                        self.assertEqual(identities.setdefault(job["id"], owner), owner)
        self.assertEqual(len(histories), 9)
        for first, second in histories.values():
            self.assertEqual(first["after"], second["before"])
            self.assertIsNot(first["after"], second["before"])
        missed = self.scopes["all"]["exclusions"]
        self.assertEqual(
            {row["id"]: row["reason"].split()[-1] for row in missed},
            {"run-10-1": "workflow_id", "run-11-1": "sha"},
        )

    def test_partial_rerun_cannot_borrow_a_passing_build(self):
        failed = self.replay("run-01-1")
        partial = self.replay("run-01-2")
        self.assertEqual(failed["blockers"], ["Tests"])
        self.assertEqual(partial["before"], failed["after"])
        self.assertEqual(partial["after"]["run_conclusion"], "success")
        self.assertEqual(partial["after"]["jobs"]["Build"]["status"], "missing")
        self.assertEqual(partial["unresolved"], ["Build"])
        self.assertEqual(partial["after"]["status"], "unknown")
        self.assertFalse(partial["receipt_current"])

    def test_optional_failure_and_fresh_success_on_rerun(self):
        docs = self.replay("run-02-1")
        again = self.replay("run-02-2")
        self.assertEqual(docs["after"]["run_conclusion"], "failure")
        self.assertTrue(docs["receipt_current"])
        self.assertEqual(docs["after"]["status"], "supported")
        self.assertEqual(again["after"]["status"], "supported")
        self.assertFalse(again["receipt_current"])
        self.assertFalse(again["verdict_changed"])
        self.assertEqual(again["revisit"], ["Build", "Tests"])

    def test_unknown_and_negative_evidence(self):
        skipped = self.replay("run-04-1")
        self.assertEqual(skipped["after"]["jobs"]["Tests"]["conclusion"], "skipped")
        self.assertEqual(skipped["after"]["status"], "unknown")
        self.assertEqual(skipped["unresolved"], ["Tests"])
        timeout = self.replay("run-05-1")
        self.assertEqual(timeout["blockers"], ["Build"])
        self.assertEqual(timeout["unresolved"], ["Tests"])
        self.assertEqual(timeout["after"]["status"], "refuted")

    def test_labelled_and_unlabelled_denominators(self):
        self.assertTrue(self.study["synthetic_only"])
        for name, scope in self.scopes.items():
            with self.subTest(scope=name):
                n = {"development": 12, "holdout": 6, "all": 18}[name]
                self.assertEqual(scope["eligible"], n)
                self.assertEqual(scope["runs"], n // 2)
                blank = scope["unlabelled"]
                self.assertEqual((blank["status_labels"], blank["receipt_labels"]), (0, 0))
                self.assertIsNone(blank["baseline_median_us"])
                self.assertIsNone(blank["premisewire_median_us"])
                key = scope["synthetic_key"]
                self.assertEqual((key["status_matches"], key["receipt_matches"]), (n, n))
                for source in (blank, key):
                    self.assertEqual(source["timing_pairs"], 0)
                    self.assertIsNone(source["reduction_bps"])
                self.assertEqual(scope["control_disagreements"], 0)
                for reader in ("application", "premisewire"):
                    self.assertEqual(scope["readers"][reader]["wrong_pairs"], 0)
        self.assertEqual(
            self.scopes["holdout"]["outcomes"], dict(supported=3, unknown=3, refuted=0)
        )

    def test_shortcuts_and_detected_errors(self):
        total = self.scopes["all"]
        self.assertEqual(
            (total["changed"], total["stale"], total["stale_same_status"]), (10, 14, 4)
        )
        self.assertEqual(
            total["readers"]["reuse_before"],
            dict(
                wrong_pairs=14,
                wrong_status=10,
                positive_predictions=5,
                false_positives=3,
                stale_called_current=14,
                current_called_stale=0,
            ),
        )
        self.assertEqual(
            total["readers"]["workflow"],
            dict(
                wrong_pairs=7,
                wrong_status=4,
                positive_predictions=6,
                false_positives=2,
                stale_called_current=4,
                current_called_stale=2,
            ),
        )
        for name, prior, workflow in (("development", 19, 5), ("holdout", 5, 5), ("all", 24, 10)):
            for method, count in (
                ("reference", 0),
                ("reuse_before", prior),
                ("workflow", workflow),
            ):
                self.assertEqual(
                    self.scopes[name]["disagreements"][method],
                    dict(detected_fields=count, missed_fields=0, spurious_fields=0),
                )
        details = {case["id"]: case for case in total["cases"]}
        self.assertEqual(details["run-02-2"]["differences"]["reuse_before"], ["review_receipt"])
        self.assertEqual(details["run-01-2"]["differences"]["workflow"], ["review_status"])
