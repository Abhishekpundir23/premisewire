"""Study controls use manufactured scores only. No inference or downloads."""

import struct
import unittest
from dataclasses import replace

from experiments.correction_targets.language import (
    MODELS,
    ORDERS,
    exact,
    fingerprint,
    lexical,
    menu,
    render,
    stamp,
    trials,
)
from experiments.correction_targets.predict import metadata
from experiments.correction_targets.score import outcomes, score, unpack

STUDY = "f47bd7bf190d93dd8f5bc5bc5cf7dad9684b082f4e18d5c06bad2d02927e190e"


def synthetic_row(t, rotation, index):
    prompt = render(t, rotation, "q17")
    logits = [int(i == index) for i in ORDERS]
    return [stamp(prompt), 160, 100, struct.pack(">5f", *logits).hex(), True]


class CorrectionStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = trials()

    def test_schedule_matches_pre_inference_fingerprint(self):
        self.assertEqual(fingerprint(), STUDY)
        for model in MODELS:
            for t in self.cases:
                hidden = replace(t, name="omitted", family="omitted", gold="omitted")
                for r in ORDERS:
                    self.assertEqual(render(hidden, r, model), render(t, r, model))
                    self.assertEqual(menu(t, r), t.options[r:] + t.options[:r])
                self.assertEqual({menu(t, r)[0] for r in ORDERS}, set(t.options))

    def test_replay_rules_and_both_kinds_of_blocked_errors(self):
        rules = [outcomes(self.cases, map(rule, self.cases)) for rule in [exact, lexical]]
        keys = (
            "correct",
            "wrong",
            "missed",
            "false_pick",
            "clarified",
            "blocked_false_pick",
            "remaining",
        )
        self.assertEqual(
            [tuple(r[k] for k in keys) for r in rules],
            [(10, 0, 30, 2, 18, 2, 0), (33, 7, 0, 16, 4, 2, 21)],
        )
        for row in rules:
            self.assertFalse(row["meets_screen"])
        foreign = [next(e.id for e in t.journal.events if e.agent != t.writer) for t in self.cases]
        bad = outcomes(self.cases, foreign)
        self.assertEqual(
            (bad["blocked_wrong"], bad["blocked_false_pick"], bad["remaining"]), (40, 20, 0)
        )
        self.assertFalse(bad["meets_screen"])

    def test_minimum_coverage_and_zero_error_are_both_required(self):
        clear = [t for t in self.cases if t.gold is not None]
        picks = [t.gold if i < 32 else None for i, t in enumerate(clear)]
        self.assertTrue(outcomes(clear, picks)["meets_screen"])
        self.assertFalse(outcomes(clear, picks[0:31] + [None] * 9)["meets_screen"])
        ambiguous = next(t for t in self.cases if t.gold is None)
        guess = next(e.id for e in ambiguous.active if e.agent == ambiguous.writer)
        self.assertFalse(outcomes(clear + [ambiguous], picks + [guess])["meets_screen"])

    def test_recover_meanings_and_count_unstable_choices(self):
        rows = [synthetic_row(t, r, menu(t, r).index(t.gold)) for t in self.cases for r in ORDERS]
        data = dict(meta=metadata("q17", STUDY), rows=rows)

        def run():
            return score("q17", data, STUDY, self.cases)

        control = run()
        self.assertEqual(control["changed"], 0)
        self.assertEqual(control["primary"], control["unanimous"])
        self.assertTrue(control["primary"]["meets_screen"])
        i = next(i for i, t in enumerate(self.cases) if t.gold is not None)
        t = self.cases[i]
        rows[i * 5 + 4] = synthetic_row(t, 4, menu(t, 4).index(None))
        changed = run()
        self.assertEqual(changed["changed"], 1)
        self.assertEqual(changed["any_wrong"], 0)
        self.assertEqual(changed["unanimous"]["missed"], 1)
        rows[0], rows[1] = rows[1], rows[0]
        self.assertRaises(ValueError, run)
        rows.pop()
        self.assertRaises(ValueError, run)

    def test_reject_changed_inputs_and_nonfinite_logits(self):
        t = self.cases[0]
        row = synthetic_row(t, 0, 10)
        prompt = render(t, 0, "q17")
        self.assertEqual(unpack(row, prompt), (0, True))
        for i, bad in enumerate(
            ["bad", True, 0, struct.pack(">5f", float("nan"), 0, 0, 0, 0).hex(), 1]
        ):
            self.assertRaises(ValueError, unpack, [*row[:i], bad, *row[i + 1 :]], prompt)
        self.assertRaises(
            ValueError, score, "q17", dict(meta=metadata("q06", STUDY), rows=[]), STUDY, self.cases
        )
