"""Check the decisions in each publication window, independently of the aggregate."""

import subprocess
import sys
import unittest

from experiments.tracked import benchmark
from premisewire import canonical


class TrackedStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.cases = cls.report["details"]

    def test_stable_report_and_counts(self):
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.tracked", "--details"], timeout=20
        )
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual(benchmark(), dict(cases=18, methods=self.report["methods"]))
        expected = {
            # answers, stale, published revision violations, unrelated retries,
            # same-fingerprint retries, loads and final source observations
            "external": (15, 6, 8, 0, 0, 18),
            "outside": (12, 4, 5, 0, 0, 16),
            "global_sql": (5, 2, 0, 2, 2, 15),
            "case_sql": (7, 2, 0, 0, 2, 16),
            "tracked": (7, 2, 0, 0, 2, 16),
        }
        for method, (answers, stale, misses, retries, pins, loads) in expected.items():
            self.assertEqual(
                self.report["methods"][method],
                dict(
                    answers=answers,
                    stale=stale,
                    revision_misses=misses,
                    avoidable_retries=retries,
                    same_pin_retries=pins,
                    loads=loads,
                    samples=loads,
                    changed_after=1,
                ),
                method,
            )
        for name, case in self.cases.items():
            self.assertEqual(case["methods"]["case_sql"], case["methods"]["tracked"], name)

    def test_final_external_check_moves_the_gap(self):
        for name in ("after_sample", "before_commit"):
            rows = self.cases[name]["methods"]
            for method, row in rows.items():
                self.assertEqual(row["sampled"], "b")
                self.assertEqual(row["calls"], ["load", "latest"])
                stale = method == "external" or (method == "outside" and name == "before_commit")
                self.assertEqual(row["answer"], {"receipt_current": True} if stale else None)
                self.assertEqual(row["outcome"], "answered" if stale else "superseded")

    def test_early_changes_and_authority_outage(self):
        for name, state in [("before_claim", "superseded"), ("unavailable_before", "unavailable")]:
            row = self.cases[name]["methods"]["tracked"]
            self.assertEqual((row["outcome"], row["calls"], row["sampled"]), (state, [], None))
        late = self.cases["unavailable_in_gap"]["methods"]["tracked"]
        self.assertEqual(
            (late["outcome"], late["sampled"], late["answer"]), ("unavailable", "b", None)
        )
        for name in ("during_load", "missed_but_visible"):
            for row in self.cases[name]["methods"].values():
                self.assertEqual((row["sampled"], row["outcome"]), ("c", "superseded"))

    def test_per_case_check_ignores_unrelated_publications(self):
        for name in ("unrelated_before", "unrelated_in_gap"):
            for method, row in self.cases[name]["methods"].items():
                expected = "superseded" if method == "global_sql" else "answered"
                self.assertEqual(row["outcome"], expected)

    def test_delivery_order_repeat_and_reversion(self):
        for name, rev, pin in [
            ("duplicate", 1, "b"),
            ("identical_new_revision", 2, "b"),
            ("restored", 3, "b"),
            ("out_of_order", 3, "c"),
        ]:
            case = self.cases[name]
            self.assertEqual((case["revision"], case["published"]), (rev, pin))
            row = case["methods"]["tracked"]
            self.assertEqual(row["rejected"], int(name == "out_of_order"))
            self.assertEqual(row["outcome"], "answered" if rev == 1 else "superseded")

    def test_hidden_correction_and_post_commit_boundary(self):
        for name in ("both_missed", "missed_in_gap"):
            case = self.cases[name]
            self.assertEqual((case["published"], case["source"]), ("b", "c"))
            for row in case["methods"].values():
                self.assertEqual((row["sampled"], row["answer"]), ("b", {"receipt_current": True}))
        self.assertEqual(
            self.cases["lagging_reader"]["methods"]["tracked"]["outcome"], "superseded"
        )
        after = self.cases["after_commit"]
        self.assertEqual((after["source"], after["after"]), ("b", "c"))
        self.assertEqual(after["methods"], self.cases["clean"]["methods"])
