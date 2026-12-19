"""Paired review histories, independently scored transitions and storage accounting."""

import unittest
from collections import Counter
from dataclasses import replace
from itertools import count, pairwise, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments import ledger
from experiments.ledger.scenarios import NOTES, histories
from premisewire import canonical
from premisewire.decision_table import prepare_table


class LedgerStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.histories = list(histories())
        with (
            patch.object(ledger, "histories", return_value=cls.histories),
            patch.object(ledger, "perf_counter_ns", count().__next__),
            patch.object(ledger, "process_time_ns", count(step=3).__next__),
        ):
            cls.report = ledger.study(measure=True, details=True)
        cls.rows = {row["key"]: row["steps"] for row in cls.report["rows"]}

    def test_snapshot_misses_and_distinct_unreviewed_notes(self):
        data = self.report
        self.assertEqual((len(self.rows), data["histories"], data["notes"]), (72, 72, 1152))
        self.assertEqual(data["required"], 792)
        for name, pending, missed, distinct, size in (
            ("adjacent", 423, 369, 243, 2808),
            ("baseline", 672, 120, 72, 14544),
            ("replay", 792, 0, 0, 16776),
            ("ledger", 792, 0, 0, 69243),
        ):
            self.assertEqual(
                data["methods"][name],
                dict(
                    pending=pending,
                    missed=missed,
                    distinct_missed=distinct,
                    unnecessary=0,
                    retained_bytes=size,
                ),
            )
        self.assertGreater(data["sqlite_bytes"], data["methods"]["ledger"]["retained_bytes"])
        self.assertEqual(
            data["timing"],
            dict(
                repeats=3,
                cpu_ns=dict.fromkeys(ledger.METHODS, 216),
                wall_ns=dict.fromkeys(ledger.METHODS, 72),
            ),
        )

    def test_raw_transition_union_at_each_inspection(self):
        totals = Counter()
        for steps in self.rows.values():
            pending = set()
            self.assertEqual(steps[0]["pending"], [])
            for before, now in pairwise(steps):
                pending.difference_update(before["acknowledged"])
                for note in NOTES:
                    if any(before["answers"][g] != now["answers"][g] for g in note["goals"]):
                        pending.add(note["id"])
                for field in ("expected", "pending", "replay"):
                    self.assertCountEqual(now[field], pending)
                totals[now["epoch"]] += len(pending)
        self.assertEqual(totals, {2: 195, 3: 243, 4: 177, 5: 177})

    def test_return_to_approved_value_and_no_new_change_are_still_pending(self):
        steps = self.rows["b1-recovered1"]
        self.assertEqual(
            [s["answers"]["release.approved"] for s in steps],
            ["supported", "conflict", "conflict", "supported", "conflict"],
        )
        self.assertEqual(steps[2]["adjacent"], [])
        self.assertIn("citation", steps[2]["pending"])
        self.assertEqual(steps[2]["acknowledged"], ["citation"])
        self.assertNotIn("citation", steps[3]["pending"])
        self.assertNotIn("recovery", steps[3]["baseline"])
        self.assertIn("recovery", steps[3]["pending"])
        # One returning goal can also leave two notes pending.
        steady = self.rows["b1-steady1"]
        self.assertEqual(steady[4]["baseline"], [])
        self.assertEqual(steady[4]["adjacent"], [])
        self.assertEqual(steady[4]["pending"], ["review", "release"])

    def test_denial_retries_and_late_acknowledgments(self):
        self.assertEqual(self.report["acknowledged"], 66)
        self.assertEqual(self.report["duplicate_applications"], 0)
        self.assertEqual(
            self.report["controls"], dict(retry_update=72, retry_ack=66, late_ack=66, withdraw=72)
        )
        for steps in self.rows.values():
            self.assertEqual(steps[4]["controls"], [dict(event="withdraw", outcome="deny")])
            if steps[2]["acknowledged"]:
                self.assertEqual(
                    steps[2]["controls"],
                    [
                        dict(event="late_ack", outcome="rejected"),
                        dict(event="retry_ack", outcome="duplicate"),
                    ],
                )
        self.assertNotIn("ticket", canonical(self.report))

    def test_v3_changes_only_release_approval(self):
        def prepared(step):
            binding = step.host["approval"]["table"]
            return prepare_table(step.tables[binding["artifact"]], binding)

        steps = self.histories[0].steps
        original, revised = prepared(steps[0]), prepared(steps[3])
        for triple in product(("yes", "no", "unknown"), repeat=3):
            facts = dict(zip(("current", "continuous", "citation"), triple, strict=True))
            expected = original.evaluate(facts)
            expected["release.approved"] = {
                "yes": "supported",
                "no": "refuted",
                "unknown": "unknown",
            }[facts["current"]]
            self.assertEqual(revised.evaluate(facts), expected)

    def test_wrong_labels_and_repeated_history_stop_the_study(self):
        history = self.histories[0]
        altered = replace(history.steps[0], answers=history.steps[1].answers)
        with self.assertRaisesRegex(ValueError, "raw export labels"):
            ledger._plan(replace(history, steps=(altered, *history.steps[1:])))
        with (
            patch.object(ledger, "histories", return_value=[history, *self.histories[:-1]]),
            self.assertRaisesRegex(ValueError, "distinct"),
        ):
            ledger.study()

    def test_incorrect_transition_metadata_and_reapplied_retry_are_detected(self):
        history = next(h for h in self.histories if h.key == "b1-recovered1")
        expected, ack = ledger._plan(history)
        with TemporaryDirectory() as directory:
            reports, events = ledger._ledger(Path(directory) / "test.db", history, ack, True)
        reports[3]["pending"][-1]["changes"][0]["observed"].pop()
        with self.assertRaisesRegex(ValueError, "transitions"):
            ledger._check(reports, expected)
        events[3][0]["outcome"] = "advanced"
        controls = [item for group in events for item in group]
        with (
            patch.object(ledger, "histories", return_value=self.histories),
            patch.object(ledger, "_pass", return_value=({}, controls, [], {}, 0)),
            self.assertRaisesRegex(ValueError, "duplicate"),
        ):
            ledger.study()
