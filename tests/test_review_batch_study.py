"""Check the batch workload, its controls and the measurement protocol offline."""

import subprocess
import sys
import unittest
from hashlib import sha256
from statistics import median
from unittest.mock import patch

from experiments import review_batch as study
from experiments.routing.corpus import questions
from premisewire import canonical, recheck
from premisewire.protocol import decode

_COMMAND = [sys.executable, "-m", "experiments.review_batch"]


class ReviewBatchStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.benchmark(details=True)

    def test_each_original_note_is_counted_once(self):
        report = self.report
        self.assertEqual(report["notes"], 64)
        self.assertEqual(report["queues"], 16)
        self.assertEqual(report["actions"], dict(ask=40, retain=10, deny=7, wait=7))
        self.assertEqual(
            report["reasons"],
            dict(
                changed=32,
                unchanged=10,
                unavailable=7,
                denied=7,
                interrupted=2,
                mismatch=3,
                unconfirmed=3,
            ),
        )
        self.assertEqual(
            report["checks"],
            dict(orders=16 * 24, access_changes=83, unaffected_neighbours=83 * 3, fully_denied=16),
        )
        self.assertEqual(
            report["rejected"],
            ["duplicate_id", "bad_grant", "opening_ahead", "conflicting_prefix", "later_baseline"],
        )

    def test_matches_original_case_openings_baselines_and_scopes(self):
        cases = {"note-" + q.key: q for q in questions()}
        for case, row in self.report["details"].items():
            for note, actual in zip(row["notes"], row["decisions"], strict=True):
                q = cases.pop(note["id"])
                self.assertEqual((row["observations"], case), (len(q.samples), q.group))
                self.assertEqual(note["opening"]["revision"], q.opening)
                self.assertEqual(note["baseline"], q.samples[q.baseline - 1]["fingerprint"])
                self.assertEqual(
                    (note["select"], note["grant"], note["confirmed"]),
                    (q.select, q.grant, q.confirmed),
                )
                self.assertEqual(actual, dict(id=note["id"], **q.guidance))
        self.assertFalse(cases)

    def test_job_reference_skips_denied_and_uses_no_reader_projection(self):
        samples = study._history(4)
        note = study._notes(samples, 1, False)[0]
        for row in samples:
            del row["status"], row["receipt"]
        self.assertEqual(
            study._reference(samples, note),
            dict(id="note-0", action="ask", reason="changed", changed=["receipt_current"]),
        )
        self.assertEqual(study._reference(None, note | dict(grant="none"))["action"], "deny")
        self.assertEqual(study._reference(None, note | dict(confirmed=None))["action"], "ask")

    def test_order_or_access_contamination_breaks_replay(self):
        real = recheck.assess_reviews

        def wrong(wire, **host):
            rows = real(wire, **host)
            if host["notes"][0]["grant"] == "none":
                rows[-1]["changed"].append("status")
            return rows

        with patch.object(recheck, "assess_reviews", side_effect=wrong):
            with self.assertRaisesRegex(ValueError, "job reference"):
                study.benchmark()

    def test_deterministic_command_and_digest(self):
        raw = subprocess.check_output([*_COMMAND, "--details"], timeout=45)
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "4248d6fc2a18a3a5268e9d5b789aa2a8bb83d1092055bd44f4b9140d39873b4a",
        )

    def test_smoke_timing_checks_every_row_without_a_speed_requirement(self):
        output = subprocess.check_output(
            [*_COMMAND, "--measure", "--smoke", "--trials", "2"], timeout=45
        )
        report = decode(output)
        self.assertTrue(report["smoke"])
        self.assertEqual(report["trials"], 2)
        rows = report["results"]
        self.assertEqual(
            [(r["observations"], r["notes"], r["mixed"]) for r in rows],
            [(4, 1, False), (4, 4, False), (4, 4, True)],
        )
        self.assertEqual(rows[-1]["reasons"], dict(denied=1, unconfirmed=1, changed=2))
        for row in rows:
            for method in ("individual", "batch"):
                value = row[method]
                self.assertEqual(len(value["elapsed_ns"]), 2)
                self.assertEqual(value["median_ns"], int(median(value["elapsed_ns"])))
                self.assertGreater(value["peak_bytes"], 0)
        for n in [True, 0, -1]:
            with self.assertRaises(ValueError):
                study.measure(trials=n, smoke=True)
