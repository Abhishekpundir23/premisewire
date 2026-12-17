"""Check the queue workload, job reference, byte counts and measured reader calls."""

import subprocess
import sys
import unittest
from hashlib import sha256
from statistics import median
from unittest.mock import patch

from experiments import cause_queue as study
from premisewire import canonical, review_cause
from premisewire.protocol import decode

_COMMAND = [sys.executable, "-m", "experiments.cause_queue"]


class CauseQueueStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.benchmark(details=True)
        cls.rows = cls.report["details"]

    def test_reviewer_and_display_contexts(self):
        self.assertEqual(len(self.rows), 256)
        self.assertEqual(len({(r["reviewer"], r["note"]["id"]) for r in self.rows}), 256)
        self.assertEqual(len({r["note"]["id"] for r in self.rows}), 64)
        self.assertEqual(len({r["packet"]["context"] for r in self.rows}), 256)
        first, second = self.rows[:2]
        self.assertEqual(first["note"], second["note"])
        self.assertNotEqual(first["reviewer"], second["reviewer"])
        self.assertEqual(first["packet"]["cause"], second["packet"]["cause"])
        self.assertEqual(self.report["attention"], dict(new=208, open=32, clear=16))
        self.assertEqual(
            self.report["events"],
            dict(access=48, change=112, lost=16, restored=16, none=48, withheld=16),
        )

    def test_sibling_results_and_prior_receipt(self):
        packets = [r["packet"] for r in self.rows[:16]]
        self.assertEqual(
            packets[0]["cause"],
            dict(kind="change", revision=3, fields=dict(status=["supported", "refuted"])),
        )
        self.assertEqual(
            packets[2]["cause"],
            dict(kind="change", revision=2, fields=dict(receipt_current=[True, False])),
        )
        self.assertEqual(packets[3]["cause"], dict(kind="lost", revision=4))
        self.assertEqual(packets[4]["cause"], dict(kind="restored", revision=5))
        self.assertEqual(
            packets[5]["cause"]["fields"],
            dict(receipt_current=[True, False], status=["supported", "refuted"]),
        )
        self.assertEqual(packets[6]["attention"], "clear")
        self.assertEqual(packets[7]["attention"], "open")
        self.assertEqual([p["cause"]["revision"] for p in packets[8:10]], [7, 8])
        self.assertEqual(
            [p["cause"] for p in packets[10:15]],
            [
                dict(kind="withheld"),
                dict(kind="access"),
                dict(kind="access"),
                None,
                dict(kind="access"),
            ],
        )
        self.assertEqual(
            packets[15]["cause"],
            dict(kind="change", revision=6, fields=dict(receipt_current=[True, False])),
        )

    def test_wire_sizes_and_actual_checks(self):
        rows = self.report["queues"]
        self.assertEqual([r["notes"] for r in rows], [1, 16, 64, 256])
        self.assertEqual([r["eligible"] for r in rows], [1, 12, 48, 192])
        for row in rows:
            count = row["notes"]
            packets = [r["packet"] for r in self.rows[:count]]
            size = sum(len(canonical(p).encode()) for p in packets)
            self.assertEqual(
                row["individual"], dict(exact=count, bytes=size, histories=row["eligible"])
            )
            self.assertEqual(
                row["shared"],
                dict(exact=count, bytes=len(canonical(packets).encode()), histories=1),
            )
            self.assertEqual(row["shared"]["bytes"] - size, count + 1)
            self.assertEqual(row["local"], dict(exact=count, bytes=0, histories=0))
        self.assertEqual(rows[-1]["shared"]["bytes"], 47921)
        self.assertEqual(rows[-1]["individual"]["bytes"], 47664)

    def test_unreadable_withheld_feed_and_rejections(self):
        blocked = self.report["withheld"]
        self.assertEqual((blocked["notes"], blocked["eligible"]), (64, 0))
        for method in ("individual", "shared", "local"):
            self.assertEqual((blocked[method]["exact"], blocked[method]["histories"]), (64, 0))
        self.assertEqual(
            self.report["rejected"],
            [
                "missing",
                "repeated",
                "swapped_reviewers",
                "old_publication",
                "withdrawn",
                "reassigned",
            ],
        )

    def test_local_control_uses_job_facts_and_projects_selected_fields(self):
        samples, _, _, reviews = study._fixture()
        for row in samples:
            if row:
                del row["status"], row["receipt"]
        actual = study._local(samples, reviews)
        expected = [(r["packet"]["attention"], r["packet"]["cause"]) for r in self.rows]
        self.assertEqual(actual, expected)
        for (_, event), item in zip(actual, reviews, strict=True):
            note = item["note"]
            if event and event["kind"] == "change":
                self.assertTrue(study._allowed(note))
                self.assertLessEqual(set(event["fields"]), set(study._FIELDS[note["select"]]))
        held = [item for item in reviews if not study._allowed(item["note"])]
        with patch.object(study, "_observation", side_effect=AssertionError):
            self.assertEqual(len(study._local(None, held)), 64)

    def test_detect_a_missing_result_or_sender_disagreement(self):
        samples, feed, host, reviews = study._fixture()
        for name in ("explain_reviews", "verify_review_causes"):
            with self.subTest(name=name), patch.object(review_cause, name, return_value=[]):
                with self.assertRaises(ValueError):
                    study._count(samples, feed, host, reviews[:1])

    def test_replay_is_deterministic(self):
        wire = subprocess.check_output([*_COMMAND, "--details"], timeout=45)
        self.assertEqual(wire, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(wire).hexdigest(),
            "57ff59b8cfddca96c777cf3ccae28575d8edda74418de5c4373eee8b0d331b43",
        )

    def test_trace_is_separate_from_timing(self):
        raw = subprocess.check_output(
            [*_COMMAND, "--measure", "--smoke", "--trials", "3"], timeout=30
        )
        report = decode(raw)
        self.assertEqual(report["warmups"], 1)
        (row,) = report["results"]
        self.assertEqual(row["notes"], 1)
        for method in ("individual", "shared", "local"):
            samples = row[method]["elapsed_ns"]
            self.assertEqual(len(samples), 3)
            self.assertEqual(row[method]["median_ns"], median(samples))
            self.assertGreater(row[method]["peak_bytes"], 0)
        for trials in [True, 0, -1]:
            with self.assertRaises(ValueError):
                study.measure(trials=trials)
        with patch.object(study.tracemalloc, "is_tracing", return_value=True):
            with self.assertRaisesRegex(ValueError, "existing allocation tracer"):
                study.measure()
