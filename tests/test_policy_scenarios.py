"""Keep direct job decisions independent and the handoff substitutions matched."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from itertools import product

from experiments.interval.corpus import cases
from experiments.policy_exchange.scenarios import decide, lookup, scenarios
from premisewire.review_interval import review_interval


class PolicyScenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = scenarios()
        cls.by_kind = {
            name: [row for row in cls.rows if row.scenario == name]
            for name in {r.scenario for r in cls.rows}
        }

    def test_aligned_trials_share_the_same_held_out_histories(self):
        self.assertEqual(len(self.rows), 186)
        self.assertEqual(len({r.key for r in self.rows}), len(self.rows))
        self.assertEqual(
            Counter(r.scenario for r in self.rows),
            dict(aligned=144, rerun=12, policy=12, outage=3, restored=3, revoked=6, withheld=6),
        )
        held_out = {
            case.feed["digest"]: case.truth
            for case in cases()
            if case.split == "test" and case.grant == "both"
        }
        for version, counts in [
            ("v1", dict(supported=30, refuted=27, unknown=15)),
            ("v2", dict(supported=63, refuted=3, unknown=6)),
        ]:
            desks = []
            for row in self.by_kind["aligned"]:
                self.assertEqual(row.sent, row.live)
                if row.live.version == version:
                    desks.append(row.live)
            self.assertEqual({d.feed["digest"]: d.truth for d in desks}, held_out)
            self.assertEqual(Counter(d.status for d in desks), counts)
            self.assertEqual({d.grant for d in desks}, {"both"})

    def test_delayed_evidence_is_a_real_extension_with_or_without_an_answer_change(self):
        for kind, changes in [("rerun", 6), ("outage", 3), ("restored", 0)]:
            group = self.by_kind[kind]
            self.assertEqual(sum(r.sent.status != r.live.status for r in group), changes)
            for row in group:
                sent, live = row.sent, row.live
                self.assertEqual((sent.grant, live.grant), ("both", "both"))
                self.assertEqual((sent.opening, sent.version), (live.opening, live.version))
                before, after = sent.feed["samples"], live.feed["samples"]
                self.assertLess(len(before), len(after))
                self.assertEqual(before, after[: len(before)])
                self.assertNotEqual(sent.feed["digest"], live.feed["digest"])
                for desk in (sent, live):
                    verified = review_interval(
                        desk.feed,
                        case_id=desk.feed["case"],
                        expected=desk.feed["digest"],
                        opening=desk.opening,
                        grant=desk.grant,
                    )
                    self.assertEqual(desk.truth, {k: verified[k] for k in desk.truth})
                if kind == "rerun":
                    self.assertGreater(after[-1]["attempt"], before[-1]["attempt"])
                elif kind == "outage":
                    self.assertIsNone(after[-1])
                else:
                    self.assertIsNone(before[-1])
                    self.assertEqual(after[-1], after[0])

    def test_policy_or_grant_changes_leave_the_same_evidence_in_place(self):
        group = self.by_kind["policy"]
        self.assertEqual(sum(r.sent.status != r.live.status for r in group), 6)
        for row in group:
            self.assertEqual((row.sent.version, row.live.version), ("v1", "v2"))
            self.assertEqual(replace(row.sent, version="v2", status=row.live.status), row.live)
        for kind in ("revoked", "withheld"):
            denied = Counter()
            for row in self.by_kind[kind]:
                limited, allowed = (
                    (row.live, row.sent) if kind == "revoked" else (row.sent, row.live)
                )
                self.assertEqual(replace(limited, grant="both"), allowed)
                denied[limited.grant] += 1
            self.assertEqual(denied, dict(status=2, receipt=2, none=2))

    def test_direct_lookup_uses_only_attempts_and_job_rows_since_opening(self):
        desk = next(r.live for r in self.by_kind["rerun"] if r.live.status == "supported")
        feed = deepcopy(desk.feed)
        for sample in feed["samples"]:
            for key in ("status", "receipt", "snapshot", "fingerprint"):
                del sample[key]
            for job in sample["jobs"].values():
                del job["state"]
        self.assertEqual(lookup(feed, desk.opening), desk.truth)
        self.assertEqual(
            lookup(feed, {"revision": len(feed["samples"])}),
            dict(current="yes", continuous="yes", citation="yes"),
        )
        for offset in (0, True, len(feed["samples"]) + 1):
            with self.assertRaises(ValueError):
                lookup(feed, {"revision": offset})

    def test_policy_truth_tables_preserve_unknown_and_failures_take_precedence(self):
        values = ("yes", "no", "unknown")
        for current, steady, matches in product(values, repeat=3):
            facts = dict(current=current, continuous=steady, citation=matches)
            expected = {"yes": "refuted", "no": "supported", "unknown": "unknown"}[steady]
            self.assertEqual(decide(facts, "v1"), expected)
            if matches == "no":
                expected = "supported"
            elif matches == "unknown" and steady == "yes":
                expected = "unknown"
            self.assertEqual(decide(facts, "v2"), expected)
        with self.assertRaises(ValueError):
            decide({}, "v3")
