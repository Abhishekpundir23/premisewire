"""Regression checks for the synthetic display schedules and comparison methods."""

import json
import unittest

from experiments.build_explanation.cases import stamp
from experiments.build_refresh.__main__ import _issue, raw
from experiments.build_refresh.cases import STAMP, opening, pairs
from experiments.build_refresh.policies import Host, local, score


class BuildRefreshStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = opening(*next(pairs()))
        cls.item = cls.case["openings"][0]
        cls.old = cls.item["old"]
        cls.trials = {row["name"]: row for row in cls.item["trials"]}

    def run_method(self, policy, name):
        t = self.trials[name]
        host = Host(t)
        result = local(policy, self.case["report"], self.old, host)
        return score(t, result, host)

    def issue(self, name):
        args = raw(self.old["answer"]), raw(self.case["report"]), *self.case["series"]
        opts = dict(expected=self.case["host"], bookmark=self.item["bookmark"])
        packet, costs = _issue(args, opts, self.trials[name])
        return json.loads(packet), costs

    def test_histories_and_replacements_are_fixed(self):
        self.assertEqual(stamp(list(pairs())), STAMP)
        self.assertEqual(len(self.trials), 15)
        self.assertEqual(self.case["report"]["question"]["jobs"], [2, 1])
        same = self.run_method("cache", "revision-before")
        other = self.run_method("cache", "revision-together")
        self.assertEqual((same["obsolete"], same["different_label"]), (1, 0))
        self.assertEqual((other["obsolete"], other["different_label"]), (1, 1))

    def test_cache_checks_cannot_observe_archive_replacement(self):
        for name in ("outage", "different-journal", "wrong-row"):
            cached = self.run_method("checked_cache", name)
            self.assertEqual((cached["archive_reads"], cached["unsupported"]), (0, 1))
            current = self.run_method("one_check", name)
            self.assertEqual((current["archive_reads"], current["withheld"]), (1, 1))
        self.assertEqual(self.run_method("checked_cache", "revision-after")["missed"], 1)

    def test_second_authority_check_detects_in_place_generation_change(self):
        name = "generation-during"
        self.assertEqual(self.run_method("one_check", name)["unsupported"], 1)
        direct = self.run_method("two_checks", name)
        checked, costs = self.issue(name)
        self.assertEqual(costs, direct)
        self.assertEqual(checked["status"], "changed")
        self.assertIsNone(checked["current"])
        self.assertNotEqual(checked["opening"], checked["closing"])

    def test_withdrawal_precedes_lookup_or_overrides_failure(self):
        for name, status, attempts in (
            ("withdrawn", "withdrawn", 0),
            ("new-poll", "recaptured", 0),
            ("withdraw-on-outage", "changed", 1),
        ):
            checked, costs = self.issue(name)
            self.assertEqual((checked["status"], checked["current"]), (status, None))
            self.assertEqual((costs["authority_reads"], costs["archive_reads"]), (2, attempts))

    def test_incomplete_record_still_supplies_a_supported_packet(self):
        checked, costs = self.issue("revision-missing")
        self.assertEqual(checked["status"], "replaced")
        self.assertEqual(costs["correct"], 1)
        self.assertIsNone(checked["current"]["answer"])
        self.assertEqual(checked["current"]["updated"]["evidence"], "uncertain")
        self.assertEqual(self.old["answer"]["updated"]["evidence"], "same")
