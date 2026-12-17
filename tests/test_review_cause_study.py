"""Check causal replay, isolated display controls, disclosure accounting and verification time."""

import subprocess
import sys
import unittest
from hashlib import sha256
from itertools import product
from statistics import median
from unittest.mock import patch

from experiments import review_cause as study
from premisewire import canonical, review_cause
from premisewire.protocol import decode

_COMMAND = [sys.executable, "-m", "experiments.review_cause"]


class ReviewCauseStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = study.benchmark(details=True)
        cls.rows = cls.report["details"]

    def test_grid_covers_every_legal_schedule_and_display_position(self):
        sequences = {
            "".join(seq)
            for seq in product("PF-", repeat=4)
            if seq[0] != "-" and "--" not in "".join(seq)
        }
        self.assertEqual((self.report["histories"], self.report["reviews"]), (44, 396))
        self.assertEqual(len(self.rows), 396)
        self.assertEqual(
            {(r["states"], r["select"], r["previous"]) for r in self.rows},
            set(product(sequences, ("receipt", "status", "both"), (1, 2, 3))),
        )
        self.assertEqual(self.report["attention"], dict(new=322, open=68, clear=6))
        self.assertEqual(self.report["events"], dict(change=144, lost=118, restored=60, none=74))
        for row in self.rows:
            self.assertEqual(row["attention"] == "new", row["cause"] is not None)
            if row["cause"]:
                self.assertGreater(row["cause"]["revision"], row["previous"])
            for key in ("interval", "jobs", "checked"):
                self.assertEqual(row["choices"][key], row["cause"])

    def test_incorrect_latest_pair_is_distinct_from_missing_an_event(self):
        for i, (exact, missed, wrong) in enumerate([(6, 46, 80), (48, 24, 60), (132, 0, 0)], 1):
            self.assertEqual(
                self.report["pair_by_previous"][f"r{i}"],
                dict(bytes=23060, exact=exact, missed=missed, wrong=wrong, extra=0),
            )
        for row in self.rows:
            pair, expected = row["choices"]["pair"], row["cause"]
            if pair and pair != expected:
                self.assertEqual(pair["revision"], 4)
                self.assertLess(expected["revision"], 4)
        self.assertEqual(
            self.report["methods"]["pair"],
            dict(
                bytes=69180,
                exact=186,
                missed=70,
                wrong=140,
                extra=0,
            ),
        )
        for name, size in [("jobs", 251424), ("interval", 79604), ("checked", 73284)]:
            self.assertEqual(
                self.report["methods"][name],
                dict(bytes=size, exact=396, missed=0, wrong=0, extra=0),
            )
        self.assertEqual(
            sum(r["sizes"]["interval"] < r["sizes"]["checked"] for r in self.rows), 138
        )

    def test_excess_values_are_counted_by_revision_and_selected_field(self):
        self.assertEqual(self.report["job_records"], 2592)
        self.assertEqual(self.report["inferable_unselected"], 864)
        self.assertEqual(self.report["pair_extra_values"], 718)
        self.assertEqual(self.report["interval_extra_values"], 928)
        for row in self.rows:
            states = row["states"]
            count = len(states) - states.count("-")
            both = row["select"] == "both"
            self.assertEqual(row["inferable_unselected"], 0 if both else count)
            self.assertEqual(row["job_records"], 2 * count)
            start = row["previous"]
            values = sum(s != "-" for s in states[start - 1 :]) * (2 if both else 1)
            cause = row["choices"]["checked"] or {}
            changed = cause.get("fields", {})
            self.assertEqual(row["interval_extra_values"], values - 2 * len(changed))
            self.assertLessEqual(set(changed), set(study._FIELDS[row["select"]]))
            for old, new in changed.values():
                self.assertNotEqual(old, new)

    def test_first_event_precedes_later_changes_and_uses_the_original_receipt(self):
        cases = self.report["cases"]
        self.assertEqual(
            cases["hidden-pass"]["cause"],
            dict(kind="change", revision=3, fields=dict(status=["refuted", "supported"])),
        )
        self.assertEqual(
            cases["separate-fields"]["cause"],
            dict(kind="change", revision=2, fields=dict(receipt_current=[True, False])),
        )
        self.assertEqual(
            cases["tied-fields"]["cause"]["fields"],
            dict(receipt_current=[True, False], status=["supported", "refuted"]),
        )
        self.assertEqual(cases["recent-baseline"]["cause"]["revision"], 3)
        self.assertEqual(cases["obsolete"]["attention"], "clear")
        self.assertEqual(cases["later-display"]["cause"]["revision"], 4)
        self.assertEqual(cases["repeat"]["attention"], "open")
        self.assertEqual(cases["interruption"]["cause"], dict(kind="lost", revision=3))
        self.assertEqual(cases["restoration"]["cause"], dict(kind="restored", revision=3))
        self.assertEqual(cases["after-gap"]["cause"]["revision"], 5)
        self.assertEqual(cases["stable-outage"]["attention"], "open")

    def test_access_and_substitutions(self):
        cases = self.report["cases"]
        for key in ("withdrawn", "narrowed", "unconfirmed", "renewed"):
            self.assertEqual(cases[key]["cause"], dict(kind="access"))
        self.assertEqual(cases["renewed-clear"]["attention"], "clear")
        self.assertEqual(cases["remains-held"]["attention"], "open")
        self.assertEqual(cases["first-held"]["cause"], dict(kind="withheld"))
        self.assertEqual(self.report["rejected"], ["checkpoint", "reviewer", "version"])

    def test_reference_needs_only_jobs_and_detects_reader_errors(self):
        samples = study._samples(9601, "PPFF")
        feed, host = study._inputs("test", samples, "status")
        with patch.object(review_cause, "explain_review", return_value=dict(cause=None)):
            with self.assertRaisesRegex(ValueError, "job reference mismatch"):
                study._check(samples, feed, host)
        with patch.object(review_cause, "verify_review_cause", return_value=dict(cause=None)):
            with self.assertRaisesRegex(ValueError, "verifier mismatch"):
                study._check(samples, feed, host)
        for sample in samples:
            del sample["receipt"], sample["status"]
        note = host["note"]
        self.assertEqual(
            study._reference(samples, note),
            (
                "new",
                dict(
                    kind="change",
                    revision=3,
                    fields=dict(status=["supported", "refuted"]),
                ),
            ),
        )
        self.assertEqual(
            study._reference(None, note | dict(grant="none")), ("new", dict(kind="access"))
        )

    def test_command_is_reproducible(self):
        raw = subprocess.check_output([*_COMMAND, "--details"], timeout=45)
        self.assertEqual(raw, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "f3b01f7c7283d0fbe3035be71c9e9c8d4403527f1a1809298f97786836bcee53",
        )

    def test_timing_checks_correctness_without_requiring_speed(self):
        raw = subprocess.check_output(
            [*_COMMAND, "--measure", "--trials", "3", "--smoke"], timeout=30
        )
        report = decode(raw)
        self.assertEqual(report["warmups"], 1)
        (row,) = report["results"]
        self.assertEqual(
            (row["observations"], row["packet_bytes"], row["feed_bytes"]), (4, 217, 3745)
        )
        self.assertEqual(len(row["elapsed_ns"]), 3)
        self.assertEqual(row["median_ns"], median(row["elapsed_ns"]))
        for trials in (0, -1, True):
            with self.assertRaises(ValueError):
                study.measure(trials=trials, smoke=True)
