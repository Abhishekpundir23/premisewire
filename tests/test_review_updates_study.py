"""Test the display schedules, job calculation, flag counts and replay command."""

import subprocess
import sys
import unittest
from collections import Counter
from hashlib import sha256
from unittest.mock import patch

from experiments import review_updates as study
from experiments.routing.corpus import questions
from premisewire import canonical, recheck


class ReviewUpdatesStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.benchmark(details=True)

    def test_every_original_note_on_every_post_opening_prefix(self):
        rows = self.report["routing"]["details"]
        self.assertEqual(len(rows), 126)
        for q in questions():
            note = [r for r in rows if r["id"] == "note-" + q.key]
            self.assertEqual(
                [r["revision"] for r in note], list(range(q.opening + 1, len(q.samples) + 1))
            )
            self.assertEqual(
                [r["previous"] for r in note], [None] + [r["revision"] for r in note[:-1]]
            )
            for row in note:
                self.assertEqual((row["case"], row["select"]), (q.group, q.select))
                self.assertEqual((row["grant"], row["confirmed"]), (q.grant, q.confirmed))
            self.assertEqual({k: note[-1][k] for k in q.guidance}, q.guidance)
        missed = [r for r in rows if r["attention"] == "new" and "different" not in r["flags"]]
        self.assertEqual(Counter(r["reason"] for r in missed), {"changed": 6, "interrupted": 2})

    def test_flags_count_displays_not_unique_notes(self):
        for name, counts, attention, scores in [
            (
                "routing",
                (16, 64, 37, 126),
                dict(clear=25, new=70, open=31),
                [(101, 0, 31), (54, 16, 0), (62, 8, 0), (70, 0, 0)],
            ),
            (
                "scripted",
                (3, 9, 28, 72),
                dict(clear=10, new=35, open=27),
                [(62, 0, 27), (8, 27, 0), (21, 14, 0), (35, 0, 0)],
            ),
        ]:
            group = self.report[name]
            self.assertEqual(
                tuple(group[k] for k in ("cases", "notes", "displays", "checks")), counts
            )
            self.assertEqual(group["attention"], attention)
            for method, (flags, missed, extra) in zip(
                ("every", "first", "different", "interval"), scores, strict=True
            ):
                self.assertEqual(
                    group["methods"][method], dict(flags=flags, missed=missed, redundant=extra)
                )
        self.assertEqual(self.report["rejected"], ["fork", "rollback", "other_id", "reused_id"])

    def _timeline(self, case, key):
        return [
            row
            for row in self.report["scripted"]["details"]
            if row["case"] == case and row["id"] == key
        ]

    def test_equal_endpoints_can_hide_a_failure_or_a_recovery(self):
        brief = self._timeline("reruns", "brief")
        self.assertEqual([r["revision"] for r in brief], [2, 3, 3, 4, 5, 7, 8, 9])
        self.assertEqual(
            [r["attention"] for r in brief],
            ["clear", "new", "open", "new", "open", "new", "new", "open"],
        )
        self.assertEqual(brief[5]["flags"], ["every", "interval"])
        self.assertTrue(all(r["attention"] == "clear" for r in self._timeline("reruns", "archive")))
        current = self._timeline("reruns", "current")
        self.assertEqual([r["attention"] for r in current], ["clear", "new"] + ["open"] * 6)
        for field, seventh in [("status", "new"), ("receipt", "open")]:
            rows = self._timeline("gaps", field)
            self.assertEqual(
                [r["attention"] for r in rows],
                ["new", "new", "open", "new", "open", "new", seventh, "new", "new", "new"],
            )
            self.assertEqual(rows[8]["flags"], ["every", "interval"])
            self.assertTrue(all(r["changed"] == [] for r in rows[1:]))

    def test_one_access_change_never_refreshes_its_neighbor(self):
        brief = self._timeline("access", "brief")
        self.assertEqual([r["attention"] for r in brief], ["new"] * 3 + ["open"] + ["new"] * 6)
        self.assertEqual(brief[-1]["instance"], "replacement")
        self.assertIsNone(brief[-1]["previous"])
        self.assertEqual(brief[-1]["flags"], ["every", "first", "different", "interval"])
        self.assertTrue(all(r["changed"] == [] for r in brief[2:8]))
        audit = self._timeline("access", "audit")
        self.assertEqual([r["attention"] for r in audit], ["new"] + ["open"] * 9)

    def test_job_reference_ignores_derived_evidence_and_skips_withheld_records(self):
        samples = study._samples(9155, "PFFPF")
        note = study._note("test", samples, "brief", "status")
        prior = dict(revision=3, grant="both", confirmed="status")
        for sample in samples:
            del sample["status"], sample["receipt"]
        decision, trigger = study._reference(samples, note, prior)
        self.assertEqual(
            decision, dict(id="brief", action="ask", reason="changed", changed=["status"])
        )
        self.assertEqual(trigger, "transition")
        for change in [dict(grant="none"), dict(confirmed=None), dict(confirmed="receipt")]:
            self.assertEqual(study._reference(None, note | change, prior)[1], "access")
            self.assertEqual(study._reference(None, note | change, prior | change)[1], "repeat")

    def test_job_reference_catches_incorrect_flags_and_terminal_checkpoints(self):
        real = recheck.review_updates

        def incorrect(wire, **options):
            rows = real(wire, **options)
            if options["case_id"] == "quill" and len(rows) == 4:
                if damage == "flag":
                    rows[0]["attention"] = "open"
                else:
                    rows[0]["checkpoint"]["tag"] = "0" * 64
            return rows

        for damage in ("flag", "checkpoint"):
            with (
                self.subTest(damage=damage),
                patch.object(recheck, "review_updates", side_effect=incorrect),
            ):
                with self.assertRaisesRegex(ValueError, "job reference mismatch at quill"):
                    study.benchmark()

    def test_replay_is_deterministic_with_and_without_details(self):
        command = [sys.executable, "-m", "experiments.review_updates"]
        raw = subprocess.check_output([*command, "--details"], timeout=30)
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "28502e57337ee6385afa32a6575bc1c8c3a855cafc0c538abb60eedba94e40aa",
        )
        summary = {"rejected": self.report["rejected"]}
        for group in ("routing", "scripted"):
            summary[group] = {k: v for k, v in self.report[group].items() if k != "details"}
        self.assertEqual(
            subprocess.check_output(command, timeout=30), (canonical(summary) + "\n").encode()
        )
