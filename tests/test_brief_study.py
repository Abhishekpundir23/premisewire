"""Check the replayed choices, controlled edits and presentation policies."""

import unittest
from collections import Counter
from unittest.mock import patch

from experiments.brief import _choices, at_acceptance, benchmark, host
from experiments.temporal.cases import cases
from premisewire import present_acceptance


class BriefStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = benchmark(details=True)
        cls.frozen = cls.report["frozen"]
        cls.changes = cls.report["mutations"]

    def test_only_current_choices_with_all_bindings_and_both_frozen_trials(self):
        self.assertEqual(self.report["histories"], 48)
        self.assertEqual(self.frozen["trials"], 1440)
        rows = [row for row in self.report["details"] if "arm" in row]
        self.assertEqual(len(rows), 1440)
        self.assertEqual(
            len({(r["request"], r["model"], r["arm"], r["order"]) for r in rows}), 1440
        )
        self.assertEqual(Counter(row["request"] for row in rows), {c["key"]: 30 for c in cases()})
        for row in rows:
            self.assertEqual(
                row["differences"], [] if row["expected"] == row["proposed"] else ["decision"]
            )
        with patch("experiments.brief._DIGESTS", {"1.7B": "0" * 64}):
            with self.assertRaisesRegex(ValueError, "frozen run"):
                next(_choices([]))

    def test_unchecked_labels_reproduce_individual_frozen_result_tables(self):
        # Correct / false reliance / obsolete reliance / abstained in v0.14.
        table = {
            "1.7B/json": (86, 45, 24, 2),
            "1.7B/prose": (107, 67, 35, 5),
            "1.7B/explicit": (154, 37, 20, 0),
            "0.6B/json": (82, 38, 21, 4),
            "0.6B/prose": (84, 34, 16, 24),
            "0.6B/explicit": (171, 14, 9, 4),
        }
        for key, stats in self.report["by_input"].items():
            self.assertEqual(
                (
                    stats["correct"],
                    stats["false_reliance"],
                    stats["obsolete_reliance"],
                    stats["withheld"],
                ),
                table[key],
            )
        live = self.frozen["methods"]["unchecked"]
        self.assertEqual((live["correct"], live["wrong_now"], live["withheld"]), (684, 717, 39))
        self.assertEqual((live["false_reliance"], live["obsolete_reliance"]), (235, 125))
        self.assertEqual(self.frozen["formerly_reliable"], 540)
        self.assertEqual(self.frozen["eligible_rely"], 360)
        self.assertEqual(self.frozen["comparisons"], dict(matched=684, mismatch=756, invalid=0))

    def test_strict_drop_and_checked_fallback_are_distinct_outcomes(self):
        strict = self.frozen["methods"]["strict"]
        self.assertEqual((strict["withheld"], strict["withheld_rely"]), (756, 142))
        for panel in (self.frozen, *self.changes.values()):
            self.assertEqual(sum(panel["comparisons"].values()), panel["trials"])
            for name, row in panel["methods"].items():
                self.assertEqual(
                    row["correct"] + row["wrong_now"] + row["withheld"], panel["trials"]
                )
                if name == "strict":
                    self.assertEqual(row["exact"], panel["comparisons"]["matched"])
                elif name != "unchecked":
                    self.assertEqual(row["exact"], panel["trials"])
                    self.assertEqual(row["stale_citation"] + row["missing_citation"], 0)
                    self.assertEqual(row["wrong_context"] + row["obsolete_reliance"], 0)

    def test_request_and_citation_edits_pass_a_label_only_check(self):
        self.assertEqual(self.changes["copy"]["comparisons"]["matched"], 48)
        self.assertEqual(self.changes["omitted_citation"]["comparisons"]["invalid"], 48)
        for name, reason in (
            ("substituted_request", "wrong_context"),
            ("copied_other", "stale_citation"),
            ("omitted_citation", "missing_citation"),
        ):
            row = self.changes[name]["methods"]["unchecked"]
            self.assertEqual((row["correct"], row["exact"], row[reason]), (48, 0, 48))
        times = self.changes["swapped_time"]["methods"]["unchecked"]
        self.assertEqual(
            (times["wrong_context"], times["wrong_now"], times["obsolete_reliance"]), (48, 30, 18)
        )

    def test_earlier_correct_packet_and_newer_publication_are_not_interchangeable(self):
        for name, n, wrong, obsolete in (
            ("correction_after_read", 21, 18, 12),
            ("input_lost", 6, 6, 3),
            ("new_revision_same_evidence", 15, 0, 0),
            ("authority_lost", 42, 36, 12),
        ):
            counts = self.changes[name]
            self.assertEqual(counts["trials"], n)
            bad = counts["methods"]["unchecked"]
            self.assertEqual(
                (bad["wrong_now"], bad["stale_citation"], bad["obsolete_reliance"]),
                (wrong, n, obsolete),
            )
            for row in self.report["details"]:
                if row.get("case") != name:
                    continue
                if name == "authority_lost":
                    self.assertIsNone(row["latest_revision"])
                else:
                    self.assertGreater(row["latest_revision"], row["accepted_revision"])
                    self.assertEqual(row["proposed_revision"], row["accepted_revision"])
        restored = next(c for c in cases() if c["restored"])
        wire, trusted = host(restored)
        old = present_acceptance(wire, **at_acceptance(wire, trusted))["claim"]
        newer = present_acceptance(wire, **trusted, proposal=old)
        self.assertEqual(newer["claim"]["revision"], old["revision"] + 2)
        self.assertEqual(newer["comparison"]["differences"], ["citation", "revision"])
        self.assertEqual(newer["claim"]["decision"], old["decision"])

    def test_logical_work_and_canonical_bytes_are_counted_separately(self):
        work = self.report["work_per_trial"]
        self.assertEqual(work["unchecked"], dict(replays=0, comparisons=0))
        self.assertEqual(work["direct"], dict(replays=1, comparisons=0))
        for method in ("application", "strict", "brief"):
            self.assertEqual(work[method], dict(replays=1, comparisons=1))
        sizes = self.frozen["bytes"]
        self.assertEqual(sizes["claim"], 277380)
        self.assertEqual(sizes["proposal"], 276753)
        self.assertGreater(sizes["brief"], sizes["claim"] + sizes["explanation"])
