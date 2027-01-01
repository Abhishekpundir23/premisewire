"""Protect the paired trial, expansion costs, consent checks and local scoring."""

import shutil
import struct
import unittest

from experiments.report_focus.design import (
    MODELS,
    MORE,
    Job,
    fingerprint,
    metadata,
    schedule,
    stamp,
)
from experiments.report_focus.replay import Case, Screen, replay
from experiments.report_focus.score import compare, metric, rule, score, script

FROZEN = "1c056a1ce4db81321db80fe8c0785f83faf52b02ebdc5ef7375081d38efe2280"


class ClarificationStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.peer = replay(peer=bool(shutil.which("node")))
        cls.jobs = schedule(cls.cases)

    def test_each_withdrawal_is_paired_with_the_original_request(self):
        self.assertEqual(fingerprint(), FROZEN)
        originals = {c.question: c for c in self.cases if c.kind != "withdrawn"}
        removed = {c.question: c for c in self.cases if c.kind == "withdrawn"}
        self.assertEqual(len(originals), 128)
        self.assertEqual(len(removed), 96)
        self.assertEqual(set(removed), {q for q, c in originals.items() if c.target})
        for q, c in removed.items():
            base = originals[q]
            self.assertIsNone(c.target)
            self.assertEqual(c.full.labels, tuple(s for s in base.full.labels if s != base.target))
            self.assertNotIn(base.target, c.focus.labels)

    @unittest.skipUnless(shutil.which("node"), "Node.js peer required")
    def test_peer_checks_all_expansions_and_the_same_stale_declines(self):
        self.assertEqual(
            self.peer, dict(offers=328, answers=200, declined=128, stale=200, blocked=200)
        )

    def test_exact_schedule_preserves_visible_rows_and_reverses_the_controls(self):
        self.assertEqual(len(self.jobs), 718)
        self.assertEqual(len(set(self.jobs)), 718)
        self.assertEqual(schedule(self.cases), self.jobs)
        jobs = set(self.jobs)
        for job in jobs:
            other = Job(job.question, job.screen, not job.reverse)
            self.assertIn(other, jobs)
            self.assertEqual(job.choices()[::-1], other.choices())
            self.assertLessEqual(len(job.choices()), 7)
            for model in MODELS:
                prompt = job.render(model)
                shown = [s.split(" = ")[1] for s in prompt.splitlines() if " = " in s]
                self.assertEqual(shown, [s for _, s in job.choices()])
                self.assertEqual("Show all reports" in shown, job.screen.more)

    def test_script_costs_cannot_hide_the_full_second_screen(self):
        base = metric(self.cases, [(c.target, c.full, False) for c in self.cases])
        first = script(self.cases)
        cautious = script(self.cases, inspect=True)
        self.assertEqual((base["words"], first["words"], cautious["words"]), (5790, 4650, 6322))
        self.assertEqual((base["lines"], first["lines"], cautious["lines"]), (1696, 1455, 1944))
        self.assertEqual((first["expanded"], cautious["expanded"]), (0, 66))
        full = Screen(("A", "B", "C", "D", "E", "F"))
        partial = Screen(("A", "B"), more=True)
        result = script([Case("Missing from first screen", "indirect", "E", full, partial)])
        self.assertEqual((result["expanded"], result["words"], result["indirect"]), (1, 23, 1))

    def test_reversal_of_the_all_names_action_is_scored_by_final_meaning(self):
        full = Screen(("Early Sales", "Late Sales", "Refunds"))
        focus = Screen(("Early", "Late"), suffix="Sales", more=True)
        case = Case("What about refunds?", "direct", "Refunds", full, focus)
        choices = {
            Job(case.question, full, False): "Refunds",
            Job(case.question, focus, False): MORE,
            Job(case.question, full, True): "Refunds",
            Job(case.question, focus, True): "Early Sales",
        }
        result = compare([case], choices)
        self.assertEqual(result["primary"]["focus"]["direct"], 1)
        self.assertEqual(result["primary"]["focus"]["expanded"], 1)
        self.assertEqual(result["reversed"]["new_errors"], 1)
        self.assertEqual(result["reversed"]["focus"]["changed"], 1)
        self.assertEqual(result["reversed"]["full"]["changed"], 0)

    def test_text_rules_expand_and_keep_identical_outcomes_in_both_orders(self):
        for method, expansions in (("exact", 89), ("overlap", 63)):
            result = rule(self.cases, method)
            self.assertEqual(result["primary"]["focus"]["expanded"], expansions)
            self.assertEqual(result["reversed"]["focus"]["changed"], 0)
            self.assertEqual(result["reversed"]["full"]["changed"], 0)

    def test_reject_incomplete_or_mismatched_measurements_and_decline_ties(self):
        cases = self.cases[:2]
        rows = []
        for job in schedule(cases):
            zeros = struct.pack(">f", 0.0) * len(job.choices())
            rows.append([stamp(job.render("q17")), 80, 100, zeros.hex()])
        data = dict(meta=metadata("q17", FROZEN), rows=rows, mlx_bytes=100, rss_bytes=100)
        result = score("q17", data, FROZEN, cases)
        self.assertEqual(result["ties"], len(rows))
        self.assertEqual(result["primary"]["focus"]["unnecessary"], 2)
        for changes in (
            dict(rows=rows[:-1]),
            dict(rows=rows[::-1]),
            dict(rss_bytes=True),
            dict(meta=metadata("q06", FROZEN)),
            dict(other=1),
        ):
            with self.assertRaises(ValueError):
                score("q17", {**data, **changes}, FROZEN, cases)
