"""Invariants of the interval study and its independent labels."""

import unittest
from collections import Counter
from dataclasses import replace
from unittest.mock import patch

from experiments.interval.corpus import cases
from premisewire import WireError

_CONTROLS = {
    "workflow": ("yes", "yes", "yes"),
    "skipped": ("yes", "unknown", "no"),
    "unresolved": ("unknown", "unknown", "no"),
    "failed": ("no", "no", "no"),
    "restored": ("yes", "unknown", "yes"),
    "outage": ("unknown", "unknown", "unknown"),
    "partial": ("unknown", "unknown", "no"),
    "gapfailure": ("no", "no", "no"),
}


class IntervalCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = cases()
        cls.blocks = [
            {r.scenario: r for r in cls.records if r.block == block} for block in range(7)
        ]

    def test_disjoint_inputs_and_one_revocation_per_block(self):
        self.assertEqual(len(self.records), 91)
        self.assertEqual(len({r.key for r in self.records}), 91)
        self.assertEqual(len({r.feed["digest"] for r in self.records}), 91)
        names, attempts = set(), set()
        for index, block in enumerate(self.blocks):
            self.assertEqual(len(block), 13)
            self.assertEqual({r.split for r in block.values()}, {"test" if index else "dev"})
            self.assertEqual(Counter(r.grant for r in block.values()), {"both": 12, "none": 1})
            revoked = block["revoked"]
            self.assertEqual(revoked.grant, "none")
            self.assertEqual(revoked.truth, {})
            with self.assertRaises(WireError):
                replace(revoked, feed={}).impact()
            rows = [row for r in block.values() for row in r.feed["samples"] if row]
            self.assertTrue(all(len(row["jobs"]) == 2 for row in rows))
            block_names = {name for row in rows for name in row["jobs"]}
            block_attempts = {row["attempt"] for row in rows}
            self.assertTrue(block_names.isdisjoint(names))
            self.assertTrue(block_attempts.isdisjoint(attempts))
            names.update(block_names)
            attempts.update(block_attempts)

    def test_counterfactual_pairs_change_just_one_intermediate_job(self):
        for block in self.blocks:
            lengths, outcomes = set(), set()
            for i in range(1, 5):
                steady, recovered = block[f"steady{i}"], block[f"recovered{i}"]
                self.assertEqual(steady.opening, recovered.opening)
                before, after = steady.feed["samples"], recovered.feed["samples"]
                lengths.add(len(before))
                self.assertEqual(before[-1], after[-1])
                self.assertTrue(all(s["status"] == "supported" for s in before))
                changed = [j for j, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
                self.assertEqual(len(changed), 1)
                at = changed[0]
                self.assertIn(at, range(1, len(before) - 1))
                self.assertEqual(before[at]["attempt"], after[at]["attempt"])
                a, b = before[at]["jobs"], after[at]["jobs"]
                self.assertEqual(a.keys(), b.keys())
                self.assertEqual([j["id"] for j in a.values()], [j["id"] for j in b.values()])
                affected = [name for name in a if a[name] != b[name]]
                self.assertEqual(len(affected), 1)
                outcomes.add(b[affected[0]]["conclusion"])
                self.assertEqual(steady.truth, dict(current="yes", continuous="yes", citation="no"))
                self.assertEqual(recovered.truth, steady.truth | {"continuous": "no"})
            self.assertEqual(lengths, {3, 4, 5, 6})
            self.assertEqual(outcomes, {"failure", "timed_out"})

    def test_controls_and_verified_patch_events(self):
        counts = Counter()
        for record in self.records:
            if record.grant == "none":
                continue
            samples = record.feed["samples"]
            self.assertEqual(samples[0]["status"], "supported")
            self.assertEqual(record.opening["revision"], 1)
            self.assertEqual(record.opening["fingerprint"], samples[0]["fingerprint"])
            impact = record.impact()
            self.assertEqual(impact["digest"], record.feed["digest"])
            self.assertEqual(impact["offset"], 1)
            self.assertEqual(impact["revision"], len(samples))
            for event, row in zip(impact["events"], samples[1:], strict=True):
                if row is None:
                    self.assertEqual(event["kind"], "outage")
                else:
                    self.assertEqual(event["after"], row["status"])
                    self.assertEqual(event["attempt"], row["attempt"])
            if record.scenario in _CONTROLS:
                if record.split == "test":
                    counts[record.scenario] += 1
                current, continuous, citation = _CONTROLS[record.scenario]
                self.assertEqual(
                    record.truth, dict(current=current, continuous=continuous, citation=citation)
                )
        self.assertEqual(counts, {name: 3 for name in _CONTROLS})

    def test_disagreement_with_raw_labels_stops_the_study(self):
        with patch("experiments.interval.corpus.review_interval", return_value={"action": "deny"}):
            with self.assertRaisesRegex(ValueError, "disagrees with raw records"):
                cases()
