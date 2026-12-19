"""Check timing arithmetic and every measurement path without an OPA install."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from itertools import count
from unittest.mock import patch

from experiments.contracts.scenarios import PINS, files, fixture, plans
from experiments.tables import cost
from integrations.opa.adapter import GOALS


class TableCost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls = Counter()
        cls.trials = [t for t in plans() if t.scenario == "aligned"]

        def evaluator(raw, facts):
            cls.calls[sha256(raw).hexdigest()] += 1
            return fixture(raw, facts)

        # Run the full benchmark through the public decision APIs. A synthetic
        # clock makes all samples ties without relying on host speed or load.
        with (
            patch.object(cost, "plans", return_value=cls.trials),
            patch.object(cost, "LocalOPA", return_value=evaluator),
            patch.object(cost, "perf_counter_ns", side_effect=count(1)),
        ):
            cls.report = cost.measure(None)

    def test_full_matrix_with_local_application_double(self):
        cost.validate(self.report)
        self.assertEqual(self.report["histories"], 72)
        self.assertEqual(set(self.calls), {pins["rego"] for pins in PINS.values()})
        for row in self.report["rows"]:
            # Two sweeps per compilation, a warm-up and 216 measured decisions.
            self.assertEqual(self.calls[PINS[row["version"]]["rego"]], 3 * 54 + 1 + 72 * 3)
            self.assertEqual(row["table_bytes"], 429)
            self.assertEqual(
                row["median_ns"], dict.fromkeys(("direct", "wire", "opa", "cold", "prepared"), 1)
            )
            self.assertEqual(row["break_even"], dict(cold=None, prepared=None))

    def test_setup_amortized_once_and_no_gain_when_slower(self):
        report = deepcopy(self.report)
        row = report["rows"][0]
        row.update(compile_ns=100, prepare_ns=7)
        row["median_ns"].update(opa=30, cold=20, prepared=10)
        row["break_even"].update(cold=10, prepared=6)
        cost.validate(report)
        row["median_ns"]["cold"] = 31
        row["break_even"]["cold"] = None
        cost.validate(report)
        row["break_even"]["prepared"] = 5
        with self.assertRaises(ValueError):
            cost.validate(report)

    def test_rejects_invalid_report_fields(self):
        for change in (
            lambda r: r.update(histories=True),
            lambda r: r.update(engine="fixture"),
            lambda r: r["rows"].reverse(),
            lambda r: r["rows"][0].update(table_bytes=428),
            lambda r: r["rows"][1].update(source_bytes=637.0),
            lambda r: r["rows"][1].update(unexpected="extra"),
            lambda r: r["rows"][0]["median_ns"].pop("wire"),
            lambda r: r["rows"][1]["median_ns"].update(prepared=True),
            lambda r: r["rows"][0].update(compile_ns=0),
            lambda r: r["rows"][1].update(prepare_ns=2**53),
            lambda r: r["rows"][0]["break_even"].update(cold=1),
        ):
            report = deepcopy(self.report)
            change(report)
            with self.assertRaises(ValueError):
                cost.validate(report)

    def test_missing_or_unpaired_history_cannot_be_measured(self):
        with (
            patch.object(cost, "LocalOPA", return_value=fixture),
            patch.object(cost, "plans", return_value=self.trials[:-1]),
            self.assertRaisesRegex(ValueError, "paired"),
        ):
            cost.measure(None)

    def test_not_every_stable_table_is_approved(self):
        with self.assertRaisesRegex(ValueError, "approved example"):
            cost._setup("v1", files(), lambda raw, facts: dict.fromkeys(GOALS, "unknown"))

    def test_changed_application_labels_and_measured_answers_fail(self):
        trial = self.trials[0]
        with self.assertRaisesRegex(ValueError, "labels"):
            cost._row(trial.version, [replace(trial, expected=[])], files(), fixture)
        expected = cost._direct(trial)
        altered = deepcopy(expected)
        altered["answers"].reverse()
        with self.assertRaisesRegex(ValueError, "differs"):
            cost._sample(lambda: altered, expected)
