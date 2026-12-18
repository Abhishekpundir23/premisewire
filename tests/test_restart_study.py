"""Regression checks for the restart comparison, including the discarded mapping."""

import os
import unittest

from experiments.restart import _outcome, benchmark


class RestartStudy(unittest.TestCase):
    def test_type_changes_and_valid_refusals_are_failures(self):
        self.assertEqual(_outcome([0], [False], True), "wrong")
        self.assertEqual(_outcome([False], None, True), "wrong")
        self.assertEqual(_outcome(None, [False], False), "valid_withheld")
        self.assertEqual(_outcome(None, [False], True), "valid_withheld")

    @unittest.skipUnless(os.name == "posix", "POSIX file checkpoints")
    def test_reopened_cases(self):
        report = benchmark(details=True)
        self.assertEqual(report["cases"], 19)
        self.assertEqual(report["without_registry"], dict(direct=5, lookup=0, refs=5))
        self.assertNotIn("timing", report)
        methods = report["methods"]
        for method, size in (("refs", 1487), ("lookup", 767)):
            self.assertEqual(
                methods[method],
                dict(
                    delivered=5,
                    rejected_at_save=2,
                    withheld_at_resume=12,
                    wrong=0,
                    valid_withheld=0,
                    checkpoints=17,
                    checkpoint_bytes=size,
                ),
            )
        self.assertEqual(methods["direct"]["delivered"], 14)
        self.assertEqual(methods["direct"]["checkpoint_bytes"], 0)
        rows = {r["case"]: r["outcomes"] for r in report["details"]}
        for row in rows.values():
            self.assertEqual(row["refs"], row["lookup"])
        for key in ("publish", "revoke", "confirm", "damage", "unavailable"):
            self.assertEqual(set(rows[key].values()), {"withheld"})
        for key in ("duplicate", "miswritten"):
            self.assertEqual(rows[key]["refs"], "rejected_at_save")
        self.assertEqual(rows["replacement"]["direct"], "delivered")
        self.assertEqual(rows["replacement"]["refs"], "withheld")
