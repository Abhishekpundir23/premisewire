"""Small independent checks for the paired archive refresh schedules."""

import unittest
from collections import Counter

from experiments.build_explanation.cases import stamp
from experiments.build_reopen.__main__ import FROZEN, check, inputs
from experiments.build_reopen.cases import cases, histories, openings
from experiments.build_reopen.policies import Host, local, score
from experiments.build_review.cases import capture


class ReopenStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples = list(cases())
        cls.digest = stamp(samples)
        cls.examples = {case["name"]: case for case in samples}

    def trial(self, name, scenario):
        case = self.examples[name]
        (trial,) = (t for t in case["trials"] if t["name"] == scenario)
        options = dict(expected=case["host"], bookmark=case["bookmark"])
        check(inputs(case), options, trial)
        return case, trial

    def test_frozen_approval_windows(self):
        self.assertEqual(self.digest, FROZEN)
        self.assertEqual(len(self.examples), 24)
        counts = Counter()
        for case in self.examples.values():
            self.assertEqual(len({t["name"] for t in case["trials"]}), 28)
            for trial in case["trials"]:
                self.assertEqual(
                    trial["reads"].count("A"),
                    1 + trial["reads"].count("1") + trial["reads"].count("2"),
                )
                counts[trial["status"]] += 1
        self.assertEqual(
            counts,
            dict(
                current=48,
                replaced=48,
                withdrawn=48,
                recaptured=24,
                changed=192,
                unavailable=216,
                replan=96,
            ),
        )

        # Omit only isolated first-record faults. Keep simultaneous approval
        # changes even when the live first read would have failed.
        totals = {k: Counter() for k in ("second", "guarded", "paired")}
        for case in self.examples.values():
            for trial in case["trials"]:
                if trial["status"] == "unavailable" and trial["fault"].endswith(("-1", "-3")):
                    continue
                for policy, total in totals.items():
                    host = Host(trial)
                    if policy == "paired":
                        host.reads = trial["reads"]
                        answer = trial["current"]
                    else:
                        answer = local(policy, case, host)
                    total.update(score(trial, answer, host))
        for key in ("guarded", "paired"):
            self.assertEqual(totals[key]["correct"], 96)
            self.assertEqual(totals[key]["withheld"], 432)
            self.assertEqual(totals[key]["second_reads"], 264)
        self.assertEqual(totals["paired"]["first_reads"], 600)
        self.assertEqual(totals["second"]["unsupported"], 192)

    def test_renewing_one_journal_retires_both_projections(self):
        case, t = self.trial("chain-before", "publish-together")
        self.assertEqual(t["reads"], "A1A")
        self.assertIsNone(t["current"])
        self.assertEqual(t["first"]["answer"], case["old"]["first"]["answer"])
        self.assertNotEqual(t["first"]["grant"], case["old"]["first"]["grant"])
        self.assertEqual(t["targets"]["first"], t["targets"]["second"])
        self.assertNotEqual(
            t["opening"]["second"]["grant"]["explanation"], stamp(case["old"]["plan"])
        )

    def test_corrected_first_answer_can_eliminate_the_question(self):
        case, t = self.trial("chain-before", "first-correction")
        self.assertEqual(case["old"]["answer"]["updated"]["evidence"], "same")
        self.assertEqual(t["first"]["updated"]["evidence"], "different")
        self.assertEqual(t["reads"], "A1A")
        self.assertIsNone(t["current"])

    def test_an_extra_poll_can_change_the_followup_pair(self):
        old, t = self.trial("timeout-before", "new-poll")
        name, desks, answer = next(h for h in histories() if h[0] == "timeout")
        desks[0]["captures"].insert(1, capture("TQQ"))
        new = next(openings(name, desks, answer))
        self.assertEqual(t["opening"]["first"]["context"], stamp(new["host"]))
        self.assertEqual(t["reads"], "A")
        self.assertEqual(old["old"]["plan"]["question"]["jobs"], [1, 2])
        self.assertEqual(new["old"]["plan"]["question"]["jobs"], [1, 3])

    def test_first_recheck_has_value_even_if_both_grants_stay_unchanged(self):
        case, t = self.trial("crossing-after", "target-3")
        self.assertEqual(t["opening"], t["closing"])
        self.assertEqual(t["reads"], "A1A2A1A")
        for name in ("second", "guarded"):
            host = Host(t)
            counts = score(t, local(name, case, host), host)
            self.assertEqual(counts["unsupported"], 1)
            self.assertEqual(counts["avoidable_second"], 0)

    def test_changed_authority_beats_a_failed_read(self):
        case, t = self.trial("tie-together", "withdraw-on-failure")
        self.assertEqual(t["status"], "changed")
        self.assertEqual(t["reads"], "A1A")
        for name in ("second", "guarded"):
            host = Host(t)
            counts = score(t, local(name, case, host), host)
            self.assertEqual(counts["avoidable_second"], int(name == "second"))

    def test_an_approved_gap_is_a_supported_second_reply(self):
        case, t = self.trial("two-before", "publish-gap")
        self.assertIsNone(t["current"]["answer"])
        self.assertEqual(t["current"]["updated"]["evidence"], "uncertain")
        host = Host(t)
        costs = score(t, local("cache", case, host), host)
        self.assertEqual(costs["different_label"], 1)
        self.assertEqual(costs["obsolete"], 1)
        self.assertEqual(costs["unsupported"], 0)
