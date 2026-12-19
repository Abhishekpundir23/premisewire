"""Validate exhaustive coverage, fixture labels, baseline scoring and example orders."""

import unittest
from collections import Counter
from math import factorial, prod
from unittest.mock import patch

from experiments import changes
from experiments.changes import oracle, timing
from experiments.changes.scenarios import cases
from premisewire import receipt, trace_changes


class ChangesStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = changes.study(details=True)
        cls.by_start = {(r["case"], tuple(r["start"])): r for r in cls.data["windows"]}
        cls.cases = {c[0]: c for c in cases()}

    def test_all_distinct_proper_prefixes_and_suffix_orders(self):
        events = {name: row[2] for name, row in self.cases.items()}
        needed = {
            name: prod(n + 1 for n in Counter(e.agent for e in history).values()) - 1
            for name, history in events.items()
        }
        self.assertEqual(len(self.by_start), len(self.data["windows"]))
        self.assertEqual(Counter(k[0] for k in self.by_start), needed)
        for (name, start), row in self.by_start.items():
            suffix = [e for e in events[name] if e.id not in start]
            lengths = Counter(e.agent for e in suffix).values()
            expected = factorial(len(suffix)) // prod(factorial(n) for n in lengths)
            self.assertEqual(row["work"]["orders"], expected)
            self.assertEqual(row["work"]["positions"], prod(n + 1 for n in lengths))
            for answer in row["findings"].values():
                for key in ("yes", "no"):
                    if answer[key] is not None:
                        self.assertCountEqual(answer[key], [e.id for e in suffix])

    def test_saving_a_position_can_turn_a_possible_conflict_into_a_certainty(self):
        row = self.by_start["r3268", ()]
        self.assertEqual(row["work"]["orders"], 20)
        self.assertEqual(row["findings"]["returned"]["count"], "14")
        self.assertEqual(row["findings"]["conflict"]["count"], "12")
        saved = self.by_start["r3268", ("desk:1", "host:1", "venue:1")]
        self.assertEqual(saved["findings"]["conflict"]["result"], "always")
        self.assertEqual(saved["findings"]["returned"]["yes"], ["venue:2", "venue:3"])
        self.assertEqual(saved["alerts"]["changed"]["endpoints_missed"], 1)
        self.assertEqual(saved["findings"]["evidence_only"]["result"], "never")

    def test_another_proof_can_arrive_before_or_after_the_dispute(self):
        row = self.by_start["r3876", ("depot:1", "scheduler:1")]
        self.assertEqual(row["work"]["orders"], 2)
        self.assertEqual(row["findings"]["changed"]["yes"], ["inventory:1", "driver:1"])
        self.assertEqual(row["findings"]["evidence_only"]["yes"], ["driver:1", "inventory:1"])
        self.assertEqual(row["alerts"]["changed"]["sorted_missed"], 1)
        self.assertEqual(row["alerts"]["evidence_only"]["endpoints_extra"], 1)

    def test_receipts_distinguish_irrelevant_facts_and_skipped_readings(self):
        _, policy, events, _, _ = self.cases["r7707"]
        host = [e for e in events if e.agent == "host"]
        self.assertEqual([e.id for e in host], ["host:1", "host:2"])
        self.assertEqual(host[-1].value, "host:1")
        check = oracle.replay(policy, "host.confirmed", (), events)
        self.assertEqual(
            [s["change"] for s in check["steps"]], ["none", "none", "verdict", "verdict"]
        )
        self.assertTrue(check["actual"]["returned"])
        self.assertFalse(check["evidence_changed"])

    def test_replay_work_and_sizes_for_both_start_types(self):
        empty, saved = self.data["empty"], self.data["saved"]
        self.assertEqual((empty["work"]["windows"], saved["work"]["windows"]), (60, 453))
        self.assertEqual((empty["work"]["orders"], saved["work"]["orders"]), (647, 1222))
        self.assertEqual((empty["work"]["receipts"], saved["work"]["receipts"]), (3558, 4834))
        self.assertEqual((empty["work"]["positions"], saved["work"]["positions"]), (573, 1993))
        self.assertEqual(
            (empty["bytes"]["all_report"], saved["bytes"]["all_report"]), (47846, 325607)
        )
        self.assertEqual(
            (saved["bytes"]["order_ids"], saved["bytes"]["ordered_reports"]), (44745, 1143544)
        )
        self.assertEqual(
            saved["alerts"]["changed"],
            dict(
                required=998,
                endpoints_missed=45,
                endpoints_extra=0,
                sorted_missed=17,
                sorted_extra=12,
            ),
        )
        self.assertEqual(saved["outcomes"]["returned"], dict(always=18, sometimes=47, never=388))

    def test_gap_count_has_opposite_conflict_witnesses(self):
        stress = self.data["stress"]
        self.assertEqual(stress["orders"], "63063000")
        self.assertEqual(stress["positions"], 625)
        conflict = stress["findings"]["conflict"]
        self.assertEqual(conflict["count"], "49718598")
        self.assertEqual(conflict["yes"][10], "host:3")
        self.assertEqual(conflict["no"][10], "venue:1")
        for key in ("returned", "changed", "evidence_only"):
            self.assertEqual(stress["findings"][key]["count"], stress["orders"])

    def test_timing_sweep_checks_reports_after_all_methods_run(self):
        case = self.cases["r3876"]
        start, paths = next(
            (s, paths)
            for s, paths in oracle.windows(case[2])
            if [e.id for e in s] == ["depot:1", "scheduler:1"]
        )
        plan = timing._methods(case, start, paths)
        for i in range(len(timing.METHODS)):
            self.assertEqual(set(timing._sample([plan], i)), set(timing.METHODS))
        plan[1]["exhaustive"] = lambda: {}
        with self.assertRaisesRegex(ValueError, "timed counts or witnesses"):
            timing._sample([plan], 0)

    def test_wrong_first_witness_wrong_step_and_wrong_receipt_each_fail_the_study(self):
        case = self.cases["r3268"]
        start, paths = next(oracle.windows(case[2]))

        def wrong_witness(*args, **kwargs):
            output = trace_changes(*args, **kwargs)
            # A legal order which still sees a conflict, but not the first one.
            output["findings"]["conflict"]["yes"][:2] = ["host:1", "desk:1"]
            return output

        def wrong_step(*args, **kwargs):
            output = trace_changes(*args, **kwargs)
            if output["steps"]:
                output["steps"][0]["change"] = "none"
            return output

        def wrong_receipt(*args):
            return dict(receipt(*args), facts={})

        for replacement in (wrong_witness, wrong_step):
            with (
                patch.object(changes, "trace_changes", replacement),
                self.assertRaisesRegex(ValueError, "change report differs"),
            ):
                changes._window(case, start, paths)
        with (
            patch.object(oracle, "receipt", wrong_receipt),
            self.assertRaisesRegex(ValueError, "receipt differs"),
        ):
            changes._window(case, start, paths)
