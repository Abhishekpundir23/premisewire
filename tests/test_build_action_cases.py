"""Check the frozen actions against the underlying approval and archive scenarios."""

import unittest
from collections import Counter

from experiments.build_actions.cases import FROZEN, cases
from experiments.build_explanation.cases import stamp
from experiments.build_reopen.__main__ import check, inputs
from experiments.build_reopen.cases import cases as earlier_cases


class BuildActionCasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = list(cases())

    def test_fresh_balanced_histories(self):
        self.assertEqual(stamp(self.samples), FROZEN)
        self.assertEqual(len({x["name"] for x in self.samples}), 40)
        contexts = {x["case"]["bookmark"]["context"] for x in self.samples}
        self.assertEqual(len(contexts), 40)
        self.assertTrue(contexts.isdisjoint(c["bookmark"]["context"] for c in earlier_cases()))
        counts = Counter((len(x["case"]["host"]["required"]), x["gold"]) for x in self.samples)
        actions = ("keep", "replace", "first", "plan", "hold")
        self.assertEqual(counts, {(n, action): 2 for n in range(3, 7) for action in actions})

    def test_all_checks_pass_but_projected_facts_differ(self):
        facts = set()
        for item in self.samples:
            case, trial = item["case"], item["trial"]
            selected = case["host"]["required"]
            for polls in case["series"]:
                jobs = polls[-1]["jobs"]
                self.assertEqual(sorted(jobs), selected)
                self.assertTrue(all(j["conclusion"] == "success" for j in jobs.values()))
            saved = case["old"]["answer"]["updated"]
            self.assertEqual(saved["verdict"], "same")
            active = trial["current"] or trial["first"]
            if active:
                self.assertEqual(active["updated"]["verdict"], "same")
            facts.add(
                (
                    len(selected),
                    saved["evidence"],
                    trial["status"],
                    trial["first"] and trial["first"]["answer"],
                    trial["current"] and trial["current"]["answer"],
                    active and active["updated"]["evidence"],
                )
            )
        self.assertEqual(len(facts), 40)

    def test_gold_matches_checked_reopenings(self):
        holds, gaps, plan_desks = set(), set(), set()
        for item in self.samples:
            case, trial, action = item["case"], item["trial"], item["gold"]
            with self.subTest(run=item["name"]):
                options = dict(expected=case["host"], bookmark=case["bookmark"])
                check(inputs(case), options, trial)
                if action in ("keep", "replace"):
                    self.assertEqual(trial["status"], "current" if action == "keep" else "replaced")
                    if trial["current"]["answer"] is None:
                        gaps.add(action)
                        self.assertEqual(trial["current"]["updated"]["evidence"], "uncertain")
                elif action in ("first", "plan"):
                    self.assertEqual(trial["status"], "replan")
                    self.assertIsNotNone(trial["first"]["answer"])
                    evidence = trial["first"]["updated"]["evidence"]
                    if action == "first":
                        self.assertIn(evidence, ("same", "different"))
                    else:
                        self.assertEqual(evidence, "uncertain")
                        old = case["old"]
                        plan_desks.add(
                            old["first"]["question"]["side"] == old["plan"]["question"]["side"]
                        )
                else:
                    self.assertEqual(action, "hold")
                    holds.add(trial["status"])
                    if trial["status"] == "replan":
                        self.assertIsNone(trial["first"]["answer"])
        self.assertEqual(holds, {"withdrawn", "recaptured", "changed", "unavailable", "replan"})
        self.assertEqual(gaps, {"keep", "replace"})
        self.assertEqual(plan_desks, {True, False})
