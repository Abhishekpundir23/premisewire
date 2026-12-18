"""Read the public comparison and recheck delivery decisions from the schedule."""

import subprocess
import sys
import unittest
from unittest.mock import patch

from experiments import review_refs as study
from premisewire import canonical
from premisewire.protocol import decode


class ReviewRefsStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.review_refs", "--details"], timeout=45
        )
        cls.report = decode(cls.raw)
        cls.rows = {row["id"]: row for row in cls.report["details"]}

    def test_approved_order_and_false_receipts(self):
        recovery = dict(id="brief", field="status", revision=3, after="supported", now="unverified")
        expiry = dict(
            id="audit", field="receipt_current", revision=2, after=False, now="unverified"
        )
        failure = dict(recovery, id="relay", revision=2, after="refuted")
        for key, result in [
            ("ready", [recovery, expiry]),
            ("recovery", [recovery]),
            ("expiry", [expiry]),
            ("combined", [failure, dict(expiry, id="relay")]),
            ("composed", [expiry, recovery]),
        ]:
            row = self.rows[key]
            self.assertEqual(row["expected"], result)
            for method in row["methods"].values():
                self.assertTrue(method["draft_valid"])
                self.assertEqual(method["outcome"], "correct")
                self.assertEqual(canonical(method["released"]), canonical(result))
        self.assertIs(self.rows["ready"]["methods"]["refs"]["released"][1]["after"], False)

    def test_genuine_but_unrequested_cells_and_transcription_errors(self):
        ready = self.rows["ready"]["methods"]
        combined = self.rows["combined"]["methods"]
        for name in ("copy", "checked", "refs"):
            a, b = ready[name]["draft"]
            c, d = combined[name]["draft"]
            for key, draft in [
                ("swap_note", [c, b]),
                ("swap_field", [d, b]),
                ("reordered", [b, a]),
                ("omitted", [a]),
                ("duplicate", [a, a]),
                ("extra", [a, b, c]),
            ]:
                self.assertEqual(self.rows[key]["methods"][name]["draft"], draft)
        error = self.rows["miswritten"]["methods"]
        self.assertIs(error["copy"]["draft"][1]["after"], True)
        self.assertEqual(error["refs"]["draft"][1], "damaged/audit.receipt_current")
        for key in [
            "swap_note",
            "swap_field",
            "reordered",
            "omitted",
            "duplicate",
            "extra",
            "miswritten",
            "other_reviewer",
        ]:
            row = self.rows[key]
            methods = row["methods"]
            self.assertEqual(methods["copy"]["outcome"], "wrong")
            for name in ("checked", "refs"):
                self.assertEqual(methods[name]["outcome"], "withheld_invalid")
                self.assertIsNone(methods[name]["released"])
            self.assertEqual(methods["template"]["released"], row["expected"])

    def test_value_match_is_separate_from_queue_identity(self):
        swapped = self.rows["other_reviewer"]
        self.assertTrue(swapped["context_changed"])
        (jo,) = swapped["methods"]["copy"]["draft"]
        self.assertEqual((jo["after"], jo["revision"]), ("refuted", 2))
        self.assertEqual(swapped["expected"], self.rows["recovery"]["expected"])
        row = self.rows["replacement"]
        self.assertTrue(row["context_changed"])
        self.assertEqual(row["expected"], self.rows["ready"]["expected"])
        methods = row["methods"]
        for name in ("copy", "checked", "template"):
            self.assertEqual(methods[name]["released"], row["expected"])
        self.assertFalse(methods["refs"]["draft_valid"])
        self.assertIsNone(methods["refs"]["released"])
        self.assertEqual(methods["refs"]["outcome"], "withheld_invalid")

    def test_invalidated_queue_blocks_even_correct_historical_words(self):
        for key in ("revoke", "confirm", "publish", "damage", "unavailable"):
            row = self.rows[key]
            self.assertIsNone(row["expected"])
            result = row["methods"]
            self.assertEqual(result["copy"]["outcome"], "wrong")
            prior = "recovery" if key == "confirm" else "ready"
            self.assertEqual(result["copy"]["released"], self.rows[prior]["expected"])
            for name in ("checked", "refs", "template"):
                self.assertEqual(result[name]["outcome"], "withheld_invalid")
                self.assertIsNone(result[name]["released"])

    def test_denominators_and_draft_bytes(self):
        self.assertEqual(self.report["cases"], len(self.rows))
        self.assertEqual((self.report["cases"], self.report["available"]), (19, 14))
        for key, valid, wrong, size in [
            ("copy", 6, 13, 2911),
            ("checked", 6, 0, 2911),
            ("refs", 5, 0, 1685),
            ("template", 14, 0, 0),
        ]:
            totals = self.report["methods"][key]
            self.assertEqual(
                totals,
                dict(
                    correct=valid,
                    wrong=wrong,
                    withheld_valid=0,
                    withheld_invalid=19 - valid - wrong,
                    bytes=size,
                    valid=valid,
                    invalid=19 - valid,
                ),
            )
            self.assertEqual(size, sum(r["methods"][key]["bytes"] for r in self.rows.values()))
        self.assertEqual(self.report["scalar_bytes"], 328)
        for row in self.rows.values():
            methods = row["methods"]
            literals = methods["copy"]["draft"]
            self.assertEqual(literals, methods["checked"]["draft"])
            self.assertEqual(len(canonical(literals).encode()), methods["copy"]["bytes"])
            scalars = [cell["after"] for cell in literals]
            self.assertEqual(len(canonical(scalars).encode()), row["scalar_bytes"])
            # Each reference contains a 3-character prefix, 43 payload characters
            # and two quotes, plus commas and brackets for the enclosing array.
            self.assertEqual(methods["refs"]["bytes"], 49 * len(literals) + 1)
            self.assertIsNone(methods["template"]["draft"])

    def test_replay_excludes_tickets_and_reference_material(self):
        self.assertNotRegex(self.raw, rb"r1\.|[0-9a-f]{64}")
        again = study.benchmark(details=True)
        self.assertEqual(self.raw, (canonical(again) + "\n").encode())
        del again["details"]
        self.assertEqual(again, study.benchmark())

    def test_an_incorrect_sender_cannot_redefine_the_job_reference(self):
        with patch.object(study, "review_values", return_value=[]):
            with self.assertRaisesRegex(ValueError, "independent job history"):
                study.benchmark()
