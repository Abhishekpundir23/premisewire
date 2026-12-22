"""Spot checks for the publication archive comparison and its two denominators."""

import json
import unittest

from experiments.build_answer.__main__ import _exercise, _poll, score
from experiments.build_answer.records import archive_rows
from experiments.build_explanation.cases import pairs
from premisewire import canonical, explain_build, pin_build


class BuildAnswerStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {name: (a, b) for _, name, a, b in pairs()}

    def prepare(self, name):
        a, b = self.samples[name]
        series = a["captures"], b["captures"]
        modes = dict(left_mode=a["mode"], right_mode=b["mode"])
        context = pin_build(*series, **modes)
        report = explain_build(*series, expected=context)
        return report, archive_rows(report, a, b), series, modes, context

    def test_script_and_checked_answer_match_without_upgrading_a_missing_number(self):
        report, trials, series, modes, context = self.prepare("SSS-2")
        explanation = canonical(report).encode()
        _poll(series, modes, report, trials[0], explanation)
        for trial in trials:
            _exercise(trial, explanation, series, context)
        answers = [json.loads(t["packet"]) for t in trials]
        self.assertEqual(
            [item["answer"] for item in answers],
            ["before", "together", "after", None, None, None],
        )
        self.assertEqual(
            [t["updated"]["evidence"] for t in answers],
            ["uncertain", "different", "different", "uncertain", "uncertain", "uncertain"],
        )
        for a in answers[3:]:
            self.assertEqual(a["updated"], report["exact"])

    def test_weight_by_all_hidden_orders_and_by_each_relation(self):
        report, trials, *_ = self.prepare("SSS-2")
        stats = score(report, trials, enumerate_pairs=True)
        # Of 13 x 3 hidden pairs, five left orders allow a match with the
        # right. Their 15 pairs include three equal and 12 different histories.
        self.assertEqual(stats["different"], 2)
        self.assertEqual(stats["uncertain"], 1)
        self.assertEqual(stats["resolved_unequal"], 24)
        self.assertEqual(stats["open_equal"], 3)
        self.assertEqual(stats["open_unequal"], 12)

    def test_wide_control_uses_two_real_splits_and_a_tie(self):
        report, trials, *_ = self.prepare("sixteen")
        self.assertEqual(
            [trial["row"]["first"] for trial in trials],
            [[1, 2], [1, 1], [2, 1], [None, 2], [1, None], [None, None]],
        )
        self.assertEqual(
            score(report, trials, enumerate_pairs=False),
            dict(questions=1, missing=3, different=2, uncertain=1),
        )

    def test_no_lookups_on_a_definite_difference(self):
        report, trials, *_ = self.prepare("order")
        self.assertEqual(report["exact"]["evidence"], "different")
        self.assertEqual(trials, [])
