"""Re-score fixed extractions with report-aligned changes."""

import unittest
from pathlib import Path

from experiments.changes.readings import audit

ROOT = Path(__file__).resolve().parents[1] / "experiments" / "transfer"


class ModelChangesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = [
            audit(ROOT / f"results-{name}.json", details=True)["orders"]
            for name in ("0.6B", "1.7B")
        ]

    def test_all_cases_count_when_models_abstain_or_supply_invalid_withdrawals(self):
        expected = [
            (52, 1, 7, 15, 22, 13, 10, 8, 3),
            (59, 1, 0, 14, 23, 15, 8, 7, 1),
            (44, 6, 10, 15, 30, 29, 18, 18, 0),
            (48, 11, 1, 15, 30, 27, 19, 19, 0),
        ]
        keys = (
            "answered",
            "invalid",
            "abstained",
            "direct_final",
            "extracted_final",
            "every_verdict",
            "every_verdict_and_change",
            "all_labels",
            "final_correct_with_earlier_false_support",
        )
        groups = [d[k] for d in self.data for k in ("primary", "rotated")]
        self.assertEqual([tuple(r[k] for k in keys) for r in groups], expected)
        for group in groups:
            self.assertEqual(len(group["rows"]), 60)
            for row in group["rows"]:
                if row["actual"] is None:
                    self.assertIn(row["extracted"], ("abstain", "invalid"))
                else:
                    self.assertEqual(len(row["actual"]), len(row["reference"]))

    def test_premature_support_for_translation(self):
        case = next(r for r in self.data[0]["primary"]["rows"] if r["case"] == "r1110")
        self.assertEqual(case["goal"], "translation.ready")
        self.assertEqual([s["status"] for s in case["actual"]], ["unknown"] + ["supported"] * 3)
        self.assertEqual([s["status"] for s in case["reference"]], ["unknown"] * 3 + ["supported"])

    def test_skipped_messages_do_not_shift_the_timeline(self):
        case = next(r for r in self.data[1]["primary"]["rows"] if r["case"] == "r5579")
        self.assertEqual([s["change"] for s in case["actual"]], ["none"] * 3)
        self.assertEqual([s["change"] for s in case["reference"]], ["evidence", "evidence", "none"])
        self.assertTrue(all(s["status"] == "unknown" for s in case["actual"] + case["reference"]))
