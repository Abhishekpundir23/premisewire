"""Independent counts, interruption boundaries and timing for the rollout study."""

import unittest
from collections import Counter
from dataclasses import replace
from itertools import count
from unittest.mock import patch

from experiments import rollout
from experiments.rollout.scenarios import scenarios
from premisewire.rollout import check_rollout


class OperatorStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = list(scenarios())
        # Exercise timing without depending on machine speed. Each interval costs one tick.
        with (
            patch.object(rollout, "_scenarios", return_value=cls.trials),
            patch.object(rollout, "perf_counter_ns", count().__next__),
        ):
            cls.report = rollout.study(measure=True, details=True)

    def test_four_methods_include_all_notes_and_separate_withheld(self):
        data = self.report
        self.assertEqual((data["histories"], data["trials"], data["notes"]), (72, 234, 936))
        self.assertEqual((data["rejected"], data["retried"]), (216, 6))
        self.assertEqual(len({row["key"] for row in data["rows"]}), 234)
        for method in ("app", "full", "indexed"):
            self.assertEqual(
                data["methods"][method],
                dict(reopen=321, renew=567, withheld=48, missed=0, unnecessary=0),
            )
        self.assertEqual(
            data["methods"]["all"],
            dict(reopen=888, renew=0, withheld=48, missed=0, unnecessary=567),
        )
        self.assertEqual(
            data["timing"],
            dict(repeats=3, setup_ns=1, total_ns=dict.fromkeys(rollout.METHODS, 234)),
        )

    def test_rules_alone_miss_changes_to_the_reviewed_evidence(self):
        self.assertEqual(
            self.report["policy_only"],
            dict(notes=288, required=243, reopen=66, missed=177, unnecessary=0),
        )
        # Even unchanged policy cells can conceal a changed answer after a rerun.
        pairs = {(t.feed["digest"], t.scenario): t for t in self.trials}
        missed = 0
        for trial in self.trials:
            if trial.scenario != "evidence":
                continue
            recent = pairs[trial.feed["digest"], "rule"].before
            for note in trial.host["notes"]:
                needed = any(trial.before[g] != trial.after[g] for g in note["goals"])
                flagged = any(recent[g] != trial.after[g] for g in note["goals"])
                missed += needed and not flagged
        self.assertEqual(missed, self.report["policy_only"]["missed"])

    def test_paired_decisions_and_single_goal_change(self):
        reopened = Counter()
        for row in self.report["rows"]:
            for note in row["notes"]:
                if note["action"] == "reopen":
                    reopened[row["scenario"]] += 1
                    if row["scenario"] == "rule":
                        self.assertEqual([c["goal"] for c in note["changes"]], ["review.required"])
                self.assertNotIn("receipt", note)
            if row["outcome"] == "deny":
                self.assertEqual((row["before"], row["after"], row["notes"]), ({}, {}, []))
        self.assertEqual(reopened, dict(rule=66, evidence=243, interrupt=12))

    def test_only_source_pin_changed_in_whitespace_control(self):
        trial = next(t for t in self.trials if t.scenario == "source")
        old, new = (trial.tables[trial.host[k]["table"]["artifact"]] for k in ("before", "after"))
        self.assertNotEqual(old, new)
        self.assertEqual(old.splitlines()[2:], new.splitlines()[2:])
        with patch.object(rollout, "verify_table"), self.assertRaisesRegex(ValueError, "obsolete"):
            rollout._rejected(trial, trial.tables)

    def test_late_withdrawal_needs_host_guard_after_checked_report(self):
        for trial in self.trials:
            if trial.scenario == "withdraw":
                with patch.object(rollout.Slot, "use", return_value=False) as publish:
                    report = rollout._exercise(trial, "full", trial.tables, {})
                    self.assertEqual(report, {"action": "deny"})
                    self.assertEqual(publish.call_count, int(trial.at_use))

    def test_interruption_rebuilds_before_a_single_publication(self):
        trial = next(t for t in self.trials if t.scenario == "interrupt")
        with patch.object(rollout, "check_rollout", wraps=check_rollout) as run:
            report = rollout._exercise(trial, "full", trial.tables, {})
        self.assertEqual(run.call_count, 2)
        self.assertEqual(len(report["notes"]), 4)
        with (
            patch.object(rollout, "check_rollout", side_effect=[report, {"action": "deny"}]),
            self.assertRaisesRegex(ValueError, "retry"),
        ):
            rollout._exercise(trial, "full", trial.tables, {})

    def test_unpaired_history_or_incorrect_application_label_stops_study(self):
        with (
            patch.object(rollout, "_scenarios", return_value=self.trials[1:]),
            self.assertRaisesRegex(ValueError, "paired"),
        ):
            rollout.study()
        trial = self.trials[0]
        row = rollout._expected(replace(trial, after=trial.before))
        with self.assertRaisesRegex(ValueError, "labels"):
            rollout._pass([trial], [row], trial.tables, [], 0)

    def test_index_must_preserve_every_receipt(self):
        trial = self.trials[0]
        row = rollout._expected(trial)
        old, new = (trial.host[k]["table"] for k in ("before", "after"))
        tables = {
            b["artifact"]: rollout.prepare_table(trial.tables[b["artifact"]], b) for b in (old, new)
        }

        def alter(*args, plan):
            result = check_rollout(*args, plan=plan)
            if plan is not None:
                result["notes"][-1]["receipt"] = "00" * 32
            return result

        with (
            patch.object(rollout, "check_rollout", side_effect=alter),
            self.assertRaisesRegex(ValueError, "change index"),
        ):
            rollout._pass([trial], [row], tables, [(old["artifact"], new["artifact"])], 0)
