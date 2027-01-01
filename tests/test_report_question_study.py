"""Check prompt isolation, the matching rules and scoring independent of model availability."""

import math
import shutil
import struct
import unittest
from itertools import groupby

from experiments.correction_targets.predict import metadata
from experiments.report_questions.design import (
    Trial,
    fingerprint,
    render,
    schedule,
    select,
    stamp,
)
from experiments.report_questions.replay import replay
from experiments.report_questions.score import rules, score, summarize, unpack

FROZEN = "d112e343b3df811d4a009739290206f9b86fb90d91f4530200993d6cec18e5c1"


def ranking(prompt, *values):
    return [stamp(prompt), 15, 100, struct.pack(f">{len(values)}f", *values).hex()]


class ReportQuestionStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.questions, cls.peer = replay(peer=bool(shutil.which("node")))
        cls.trials = schedule(cls.questions)

    def test_frozen_rotation_balance_and_removed_target(self):
        self.assertEqual(fingerprint(), FROZEN)
        self.assertEqual(self.trials, schedule(self.questions))
        self.assertEqual(len(self.trials), 160)
        self.assertEqual(sum(len(t.options) for t in self.trials), 736)
        for t in self.trials:
            n = len(t.options)
            self.assertEqual(len(set(t.options)), n)
            for p in range(n):
                self.assertCountEqual([t.menu(i)[p] for i in range(n)], t.options)

        def by_question(t):
            return t.question

        for _, items in groupby(sorted(self.trials, key=by_question), by_question):
            group = sorted(items, key=lambda t: t.kind)
            original = group[0]
            if original.target is None:
                self.assertEqual(len(group), 1)
            else:
                reduced = group[1]
                self.assertEqual(reduced.kind, "withdrawn")
                self.assertEqual(
                    reduced.options, tuple(k for k in original.options if k != original.target)
                )
                choices = render("q17", "Which export?", reduced.options).splitlines()
                displayed = [line.split(" = ", 1)[1] for line in choices if " = " in line]
                self.assertNotIn(original.target, displayed)
                self.assertEqual(displayed, [k or "Ask for clarification" for k in reduced.options])

    @unittest.skipUnless(shutil.which("node"), "Node.js peer required")
    def test_peer_confirms_declines_and_rejects_changed_inputs(self):
        self.assertEqual(
            self.peer, dict(menus=232, answers=136, declined=96, stale=136, changed=232)
        )

    def test_partial_names_and_overlapping_terms_are_not_confirmation(self):
        menu = ("Blue Cars", "New Blue Cars", "Red Bikes", None)
        self.assertIsNone(select("exact", "Please show New Blue Cars", menu))
        self.assertEqual(select("overlap", "New Blue Cars", menu), "New Blue Cars")
        self.assertIsNone(select("overlap", "cars cars", menu))
        self.assertIsNone(select("exact", "Blue Carsick", menu))
        self.assertIsNone(select("overlap", "missing", menu))
        self.assertEqual(rules(self.trials, "exact")["primary"]["withdrawn"], 3)
        self.assertEqual(rules(self.trials, "overlap")["primary"]["withdrawn"], 19)

    def test_margin_tie_and_invalid_measurements(self):
        options = ("First", "Second", "Third", None)
        self.assertEqual(unpack(ranking("x", 3, 1, 1, 0), "x", options), ("First", True, False))
        self.assertEqual(unpack(ranking("x", 3, 3, 1, 0), "x", options), (None, False, True))
        self.assertEqual(unpack(ranking("x", 2, 3, 1, 0), "x", options), ("Second", False, False))
        for bad in (
            ranking("x", 3, 1, 1),
            ranking("x", math.nan, 1, 2, 3),
            ranking("x", 1, 2, 3, math.inf),
            ranking("y", 1, 2, 3, 4),
            [stamp("x"), True, 100, "00" * 16],
        ):
            with self.assertRaises(ValueError):
                unpack(bad, "x", options)

    def test_schedule_and_measurements_are_bound_before_scoring(self):
        trial = Trial(
            "direct", "Where is Northern?", ("Northern", "East", "West", "South", None), "Northern"
        )
        rows = [
            ranking(render("q17", trial.question, trial.menu(i)), 5, 1, 1, 1, 1) for i in range(5)
        ]
        data = dict(meta=metadata("q17", FROZEN), rows=rows, mlx_bytes=100, rss_bytes=100)
        result = score("q17", data, FROZEN, [trial])
        self.assertEqual(result["primary"]["direct"], 1)
        self.assertEqual(result["changed"]["original"], 1)
        self.assertEqual(result["unanimous"]["unnecessary"], 1)
        for changes in (
            dict(rows=rows[1:]),
            dict(rows=list(reversed(rows))),
            dict(rss_bytes=True),
            dict(meta=metadata("q06", FROZEN)),
        ):
            with self.assertRaises(ValueError):
                score("q17", {**data, **changes}, FROZEN, [trial])

    def test_large_errors_count_wrong_visible_ambiguous_and_missing_selections(self):
        options = ("First", "Second", "Third", None)
        batch = [
            Trial(kind, "Which?", options, "First" if kind == "direct" else None)
            for kind in ("direct", "unclear", "missing", "withdrawn")
        ]
        result = summarize(batch, [[("Second", True)] * 4 for _ in batch])
        self.assertEqual(result["primary"]["large_error"], 4)
        self.assertEqual(result["primary"]["wrong"], 1)
        self.assertEqual(result["primary"], result["unanimous"])
