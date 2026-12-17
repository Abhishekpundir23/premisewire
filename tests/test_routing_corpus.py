"""Invariants of the synthetic runs and their independent answer key."""

import unittest
from collections import Counter, defaultdict
from unittest.mock import patch

from experiments.routing.corpus import _observe, questions
from premisewire.observer import build_feed


class RoutingCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = questions()
        cls.by_run = defaultdict(list)
        for row in cls.rows:
            cls.by_run[row.group].append(row)

    def test_paraphrases_share_one_run_and_split(self):
        self.assertEqual(len(self.rows), 64)
        self.assertEqual(len({row.key for row in self.rows}), 64)
        self.assertEqual(len({row.text for row in self.rows}), 64)
        self.assertEqual(
            Counter(row.split for row in self.rows), {"development": 16, "heldout": 48}
        )
        ids = set()
        patterns = set()
        for group, rows in self.by_run.items():
            self.assertEqual(len(rows), 4)
            self.assertEqual(len({row.split for row in rows}), 1)
            self.assertEqual({row.select for row in rows}, {"status", "receipt", "both"})
            samples = rows[0].samples
            self.assertTrue(2 <= len(samples) <= 5)
            self.assertEqual(build_feed(case_id=group, samples=samples)["samples"], samples)
            self.assertTrue(all(row.samples == samples for row in rows))
            run_id = samples[0]["run_id"]
            self.assertTrue(all(s is None or s["run_id"] == run_id for s in samples))
            ids.add(run_id)
            # A different SHA or job ID alone does not make a new history.
            patterns.add(
                tuple(
                    None
                    if sample is None
                    else (
                        sample["attempt"],
                        *((j["status"], j["conclusion"]) for j in sample["jobs"].values()),
                    )
                    for sample in samples
                )
            )
        self.assertEqual(len(ids), 16)
        self.assertEqual(len(patterns), 16)

    def test_heldout_mix_and_access_controls(self):
        rows = [row for row in self.rows if row.split == "heldout"]
        self.assertEqual(
            Counter(row.gold for row in rows),
            dict(retain=8, status=8, receipt=8, both=8, review=6, wait=5, deny=5),
        )
        self.assertEqual(
            Counter(row.guidance["reason"] for row in rows if row.gold == "review"),
            dict(interrupted=2, mismatch=2, unconfirmed=2),
        )
        for row in rows:
            self.assertEqual(row.gold == "deny", row.grant not in ("both", row.select))
            if row.gold in ("review", "deny", "wait", "retain"):
                self.assertEqual(row.guidance["changed"], [])
            if row.gold == "wait":
                self.assertIsNone(row.samples[-1])
        self.assertTrue(any(q.gold == "deny" and q.grant != "none" for q in rows))
        self.assertTrue(any(q.gold == "deny" and q.samples[-1] is None for q in rows))

    def test_job_reference_works_without_derived_fields_and_agrees_with_capture(self):
        for row in self.rows:
            self.assertTrue(1 <= row.baseline <= row.opening < len(row.samples))
            self.assertIsNotNone(row.samples[row.opening - 1])
            original = row.samples[row.baseline - 1]["receipt"]
            jobs = []
            for sample, observation in zip(row.samples, row.observations, strict=True):
                if sample is None:
                    jobs.append(None)
                    self.assertIsNone(observation)
                    continue
                self.assertEqual(set(sample["jobs"]), {"Build", "Tests"})
                jobs.append(
                    dict(
                        attempt=sample["attempt"],
                        jobs={
                            name: {k: job[k] for k in ("id", "status", "conclusion")}
                            for name, job in sample["jobs"].items()
                        },
                    )
                )
                self.assertEqual(
                    observation,
                    dict(status=sample["status"], receipt_current=sample["receipt"] == original),
                )
            self.assertEqual(_observe(jobs, row.baseline), row.observations)

    def test_reference_rejects_divergent_guidance(self):
        with patch("experiments.routing.corpus.assess_review", return_value={}):
            with self.assertRaisesRegex(ValueError, "disagrees with job reference"):
                questions()

    def test_same_opening_and_scope_can_change_followup_with_baseline(self):
        pair = [q for q in self.by_run["cobalt"] if q.select == "both"]
        self.assertEqual({(q.opening, q.grant, q.confirmed) for q in pair}, {(2, "both", "both")})
        self.assertEqual({q.baseline: q.gold for q in pair}, {1: "status", 2: "both"})

    def test_intervening_failure_and_nondecisive_jobs(self):
        passed = next(q for q in self.by_run["quill"] if q.select == "status")
        self.assertEqual(
            [o["status"] for o in passed.observations], ["supported", "refuted", "supported"]
        )
        self.assertEqual(passed.gold, "status")
        docs = next(q for q in self.by_run["tide"] if q.opening == 2)
        self.assertEqual(docs.samples[-1]["run_conclusion"], "failure")
        self.assertEqual(docs.observations[-1], dict(status="supported", receipt_current=True))
        self.assertEqual(docs.gold, "retain")
        skipped = next(q for q in self.by_run["finch"] if q.opening == 2)
        self.assertEqual(skipped.observations[-1], dict(status="unknown", receipt_current=False))
        self.assertEqual(skipped.gold, "retain")
