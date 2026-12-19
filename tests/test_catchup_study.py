"""Check the offline comparison against answer changes and serialized inputs."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from itertools import count, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments import catchup
from experiments.catchup.scenarios import batch
from experiments.ledger.scenarios import NOTES, histories
from premisewire import canonical


class CatchUpStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.histories = list(histories())
        with patch.object(catchup, "histories", return_value=cls.histories):
            cls.data = catchup.study(details=True)
        cls.rows = {(r["key"], r["epoch"]): r for r in cls.data["rows"]}

    def test_final_checks_use_every_change_and_count_each_note_once(self):
        self.assertEqual(
            (self.data["histories"], self.data["windows"], len(self.rows)), (72, 144, 144)
        )
        self.assertEqual((self.data["notes"], self.data["required"]), (576, 486))
        counts = Counter()
        for (_, end), row in self.rows.items():
            steps = [s["answers"] for s in row["steps"]]
            self.assertEqual(len(steps), end)
            for note in NOTES:
                name = note["id"]
                changes = [
                    i
                    for i, (a, b) in enumerate(pairwise(steps), 2)
                    if any(a[g] != b[g] for g in note["goals"])
                ]
                found = any(steps[0][g] != steps[-1][g] for g in note["goals"])
                self.assertEqual(found, name in row["endpoint"])
                for field in ("expected", "replay", "sequential", "catchup"):
                    self.assertEqual(name in row[field], bool(changes))
                if changes:
                    summary = next(item for item in row["pending"] if item["id"] == name)
                    self.assertEqual(
                        (summary["first_epoch"], summary["last_epoch"], summary["updates"]),
                        (changes[0], changes[-1], len(changes)),
                    )
                    counts[end, "required"] += 1
                    if not found:
                        counts[end, "missed"] += 1
                    elif len(changes) > 1:
                        counts["multiple"] += 1
        self.assertEqual(
            counts,
            {
                (4, "required"): 243,
                (5, "required"): 243,
                (4, "missed"): 72,
                (5, "missed"): 48,
                "multiple": 108,
            },
        )
        self.assertEqual(self.data["endpoint_multiple_updates"], counts["multiple"])
        for method in catchup.METHODS:
            missed = 120 if method == "endpoint" else 0
            self.assertEqual(
                self.data["methods"][method],
                dict(pending=486 - missed, missed=missed, unnecessary=0),
            )

    def test_offline_windows_are_independent_and_do_not_acknowledge_any_note(self):
        short = self.rows["b1-recovered1", 4]
        long = self.rows["b1-recovered1", 5]
        self.assertEqual(short["steps"], long["steps"][:-1])
        self.assertNotIn("recovery", short["endpoint"])
        self.assertIn("recovery", long["endpoint"])
        for row in (short, long):
            self.assertEqual(row["catchup"], ["review", "release", "citation", "recovery"])
            self.assertEqual(row["pending"][-1]["first_epoch"], 2)
            self.assertEqual(
                row["pending"][-1]["changes"][0]["observed"], ["conflict", "supported"]
            )
        self.assertNotEqual(short["pending"][-1]["ticket"], long["pending"][-1]["ticket"])

    def test_one_current_grant_and_no_baseline_stamp_in_delivery(self):
        steps = self.histories[0].steps
        delivery = batch(steps)
        self.assertEqual(delivery.stamp, b"".join(s.stamp for s in steps[1:]))
        record = deepcopy(delivery.host)
        history = record.pop("history")
        self.assertEqual(record, steps[-1].host)
        for item, s in zip(history, steps[1:-1], strict=True):
            self.assertEqual(set(item), {"epoch", "expected", "revision", "previous", "table"})
            self.assertEqual(item["previous"], s.host["previous"])
            self.assertEqual(item["revision"], len(s.feed["samples"]))
            self.assertEqual(item["expected"], s.feed["digest"])
        delivery.host["history"][0]["table"]["goals"].clear()
        self.assertTrue(steps[1].host["approval"]["table"]["goals"])
        with self.assertRaises(ValueError):
            batch(steps[:2])

    def test_serialized_inputs_are_separate_from_storage_and_stamps(self):
        sizes = self.data["sizes"]
        self.assertEqual(
            sizes["sequential"], dict(feed=1750735, stamp=16128, authority=471744, retained=156198)
        )
        self.assertEqual(
            sizes["catchup"], dict(feed=500210, stamp=16128, authority=290232, retained=156198)
        )
        for history in self.histories:
            for end in (4, 5):
                step = history.steps[end - 1]
                row = self.rows[history.key, end]["sizes"]
                self.assertEqual(row["catchup"]["feed"], len(canonical(step.feed).encode()))
                self.assertEqual(row["sequential"]["feed"], (end - 1) * row["catchup"]["feed"])
                self.assertEqual(
                    row["catchup"]["authority"],
                    len(canonical(batch(history.steps[:end]).host).encode()),
                )
                for method in row.values():
                    self.assertEqual(method["stamp"], 32 * (end - 1))
                self.assertEqual(row["sequential"]["retained"], row["catchup"]["retained"])

    def test_probes_check_rollback_and_duplicate_delivery_outside_timing(self):
        self.assertEqual(self.data["partial_updates"], 0)
        controls = dict(omission="rejected", reorder="rejected", withdraw="deny", retry="duplicate")
        self.assertEqual(self.data["controls"], dict.fromkeys(controls, 144))
        for row in self.rows.values():
            self.assertEqual(row["controls"], controls)
        plans = list(catchup._plan(self.histories[0]))
        with (
            patch.object(catchup, "perf_counter_ns", count().__next__),
            patch.object(catchup, "process_time_ns", count(step=3).__next__),
            patch.object(catchup, "_probes", side_effect=AssertionError("timed probes")),
        ):
            for rotation in (1, 2, 3):
                rows, times = catchup._sweep(plans, rotation)
                self.assertEqual(
                    times,
                    dict(
                        cpu_ns=dict.fromkeys(catchup.METHODS, 6),
                        wall_ns=dict.fromkeys(catchup.METHODS, 2),
                    ),
                )
                for row in rows:
                    self.assertEqual(row, dict(self.rows[row["key"], row["epoch"]], controls={}))

    def test_modified_state_after_rejection_is_detected(self):
        plan = next(catchup._plan(self.histories[0]))
        with (
            TemporaryDirectory() as root,
            patch.object(
                catchup, "_snapshot", side_effect=["initial", "changed", "initial", "initial"]
            ),
            self.assertRaisesRegex(ValueError, "partial update"),
        ):
            catchup._window(Path(root), 0, plan, 0, Counter(), Counter())

    def test_changed_labels_or_missing_transition_are_detected(self):
        history = next(h for h in self.histories if h.key == "b1-recovered1")
        steps = history.steps
        wrong = replace(steps[1], answers=steps[0].answers)
        with self.assertRaisesRegex(ValueError, "raw export labels"):
            list(catchup._plan(replace(history, steps=(steps[0], wrong, *steps[2:]))))
        _, _, _, truth = next(catchup._plan(history))
        approval = steps[3].host["approval"]
        report = dict(
            action="advanced",
            case=approval["case"],
            reviewer=approval["reviewer"],
            epoch=4,
            pending=deepcopy(self.rows[history.key, 4]["pending"]),
        )
        report["pending"][-1]["changes"][0]["observed"].pop()
        with self.assertRaisesRegex(ValueError, "transitions"):
            catchup._check(report, truth, steps[3])
