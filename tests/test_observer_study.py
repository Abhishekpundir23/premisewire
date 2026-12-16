"""Check authorized order, held questions and source truth independently."""

import subprocess
import sys
import unittest
from hashlib import sha256
from itertools import accumulate, permutations

from experiments.observer import benchmark
from premisewire import canonical


class ObserverStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.rows = cls.report["details"]

    def test_totals_and_offline_replay(self):
        report = self.report
        self.assertEqual(
            (report["schedules"], report["deliveries"], report["advances"]), (31, 89, 45)
        )
        ranked = dict(
            reversions=0,
            blocked=0,
            behind=0,
            questions=85,
            reasks=42,
            avoidable_reasks=0,
            wrong_final=0,
            missed_source=2,
            wrong_fields=2,
            unavailable=0,
        )
        self.assertEqual(
            report["methods"],
            {
                "arrival": dict(
                    ranked,
                    reversions=28,
                    behind=33,
                    reasks=73,
                    avoidable_reasks=23,
                    wrong_final=20,
                    missed_source=21,
                    wrong_fields=17,
                    unavailable=2,
                ),
                "contiguous": dict(
                    ranked,
                    blocked=15,
                    behind=20,
                    reasks=40,
                    wrong_final=2,
                    missed_source=4,
                    wrong_fields=4,
                ),
                "ranked": ranked,
                "observer": ranked,
            },
        )
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.observer", "--details"], timeout=40
        )
        self.assertEqual(raw, (canonical(report) + "\n").encode())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "817456b6252431d38c1f7e6c6a2af34629f4154d0105969e2689e897e383d8cd",
        )

    def test_every_permutation_against_the_authorized_positions(self):
        for name, digits in [
            ("progress", "123"),
            ("rerun", "123"),
            ("receipt", "123"),
            ("outage", "123"),
            ("repeat", "223"),
            ("gap", "13"),
            ("hidden", "12"),
        ]:
            for order in set(permutations(digits)):
                key = name + "-" + "".join(order)
                row = self.rows[key]
                self.assertEqual(row["order"], list(map(int, order)))
                result = row["methods"]["observer"]
                self.assertEqual(row["methods"]["arrival"]["heads"], row["order"], key)
                self.assertEqual(row["methods"]["ranked"], result, key)
                expected = list(accumulate(row["order"], max))
                self.assertEqual(result["heads"], expected, key)
                for prior, head, turn in zip(
                    [1, *expected[:-1]], expected, result["turns"], strict=True
                ):
                    if row["source"][prior - 1] is None:
                        self.assertIsNone(turn)
                    elif head == prior:
                        self.assertEqual(turn, "answered")
                    elif row["source"][head - 1] is None:
                        self.assertEqual(turn, "unavailable")
                    else:
                        self.assertEqual(turn, "superseded")

    def test_rerun_reversal_and_receipt_only_error(self):
        for name, arrival_status in (("rerun-312", "refuted"), ("receipt-312", "supported")):
            methods = self.rows[name]["methods"]
            self.assertEqual(methods["arrival"]["answer"]["status"], arrival_status)
            self.assertEqual(
                methods["observer"]["answer"], dict(status="supported", receipt_current=False)
            )
            self.assertEqual(methods["observer"]["turns"], ["superseded", "answered", "answered"])
        self.assertTrue(self.rows["receipt-312"]["methods"]["arrival"]["answer"]["receipt_current"])

    def test_recovery_restores_same_capture_but_requires_new_question(self):
        case = self.rows["outage-312"]
        self.assertEqual(case["source"][0], case["source"][2])
        methods = case["methods"]
        self.assertIsNone(methods["arrival"]["answer"])
        self.assertEqual(methods["observer"]["turns"], ["superseded", "answered", "answered"])
        self.assertEqual(
            methods["observer"]["answer"], dict(status="supported", receipt_current=True)
        )
        self.assertEqual(
            self.rows["outage-231"]["methods"]["observer"]["turns"],
            ["unavailable", None, "answered"],
        )

    def test_repeated_poll_and_missing_delivery(self):
        for row in self.rows["repeat-223"]["methods"].values():
            self.assertEqual(row["turns"], ["superseded", "answered", "superseded"])
        gap = self.rows["gap-31"]["methods"]
        self.assertEqual(gap["contiguous"]["heads"], [1, 1])
        self.assertTrue(gap["contiguous"]["answer"]["receipt_current"])
        self.assertEqual(gap["observer"]["heads"], [3, 3])
        self.assertFalse(gap["observer"]["answer"]["receipt_current"])

    def test_unseen_rerun_is_outside_every_method(self):
        for order in ("12", "21"):
            row = self.rows[f"hidden-{order}"]
            self.assertFalse(row["source"][-1]["receipt_current"])
            for method in row["methods"].values():
                self.assertEqual(method["answer"], dict(status="supported", receipt_current=True))
