"""Durability, trust assumptions and summary parity of the local SQLite control."""

import sqlite3
import unittest
from dataclasses import replace
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.ledger import application as app
from experiments.ledger.scenarios import histories


class ApplicationStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.histories = list(histories())
        cls.recovered = next(h for h in cls.histories if h.key == "b1-recovered1")

    def test_identical_workload_and_exact_summary_counts(self):
        wall = count()
        with (
            patch.object(app, "histories", return_value=self.histories),
            patch.object(app, "perf_counter_ns", wall.__next__),
            patch.object(app, "process_time_ns", count(step=2).__next__),
        ):
            report = app.study(measure=True)
        self.assertEqual(next(wall), 72 * 2 * 2 * 3)
        self.assertEqual((report["histories"], report["notes"]), (72, 1152))
        self.assertEqual((report["required"], report["acknowledged"]), (792, 66))
        for name, size in (("application", 48243), ("ledger", 69243)):
            self.assertEqual(
                report["methods"][name],
                dict(pending=792, missed=0, distinct_missed=0, unnecessary=0, retained_bytes=size),
            )
            self.assertGreater(report["sqlite_bytes"][name], size)
        self.assertEqual(
            report["timing"],
            dict(
                repeats=3,
                cpu_ns=dict.fromkeys(app.METHODS, 144),
                wall_ns=dict.fromkeys(app.METHODS, 72),
            ),
        )

    def test_both_methods_open_a_full_immediate_transaction_for_each_operation(self):
        connect = sqlite3.connect
        traces = []

        def trace(*args, **kwargs):
            connection = connect(*args, **kwargs)
            traces.append([])
            connection.set_trace_callback(traces[-1].append)
            return connection

        with TemporaryDirectory() as directory, patch.object(sqlite3, "connect", trace):
            app._application(Path(directory) / "app.db", self.recovered, True)
            app._ledger(Path(directory) / "ledger.db", self.recovered, True, probe=False)
        # One enrollment, four advances, one acknowledgment, per method.
        self.assertEqual(len(traces), 12)
        for statements in traces:
            self.assertEqual(statements[:2], ["PRAGMA synchronous=FULL", "BEGIN IMMEDIATE"])
            self.assertEqual(statements[-1], "COMMIT")

    def test_application_uses_jobs_and_catalog_only(self):
        truth, ack = app._plan(self.recovered)
        steps = tuple(replace(s, answers={}, stamp=b"", tables={}) for s in self.recovered.steps)
        history = replace(self.recovered, steps=steps)
        with TemporaryDirectory() as directory:
            reports = app._application(Path(directory) / "app.db", history, ack)
        self.assertEqual(reports, truth)
        self.assertEqual(reports[3][-1]["changes"][0]["observed"], ["conflict", "supported"])
        self.assertEqual(reports[4][-1]["updates"], 3)
        self.assertNotIn("citation", [n["id"] for n in reports[3]])

    def test_out_of_order_attempts_leave_pending_summaries_intact(self):
        first, second, third, fourth, _ = self.recovered.steps
        with TemporaryDirectory() as directory:
            path = Path(directory) / "app.db"
            app._apply(path, first)
            app._apply(path, second)
            with self.assertRaisesRegex(ValueError, "ordered"):
                app._apply(path, fourth)
            app._apply(path, third)
            with self.assertRaisesRegex(ValueError, "epoch"):
                app._apply(path, second, "citation")
            self.assertIn("citation", [n["id"] for n in app._apply(path, fourth)])

    def test_report_with_right_note_ids_but_wrong_history_is_rejected(self):
        truth, ack = app._plan(self.recovered)
        wrong = [list(rows) for rows in truth]
        wrong[-1][-1] = dict(wrong[-1][-1], updates=1)
        with (
            patch.object(app, "_application", return_value=wrong),
            self.assertRaisesRegex(ValueError, "summaries"),
        ):
            app._sweep([(self.recovered, truth, ack)], 0)
