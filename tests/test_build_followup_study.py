"""Fast examples from the independent second-question study."""

import json
import unittest

from experiments.build_answer.records import archive_rows
from experiments.build_explanation.cases import pairs
from experiments.build_followup.__main__ import exercise
from experiments.build_followup.reference import choices, realizations
from experiments.build_followup.study import compare
from experiments.build_review.direct import schedules
from premisewire import canonical, explain_build, pin_build


class BuildFollowupStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {name: (a, b) for _, name, a, b in pairs()}

    def prepare(self, name, relation, n=3):
        a, b = self.samples[name]
        series = a["captures"], b["captures"]
        host = pin_build(*series, left_mode=a["mode"], right_mode=b["mode"])
        report = explain_build(*series, expected=host)
        trial = next(
            t for t in archive_rows(report, a, b) if json.loads(t["packet"])["answer"] == relation
        )
        first = json.loads(trial["packet"])
        candidates = choices((a, b), first)
        selected, stats = compare(first, candidates, n)
        rows = list(realizations(trial, selected, len(candidates)))
        return rows, stats, (canonical(report).encode(), series, host)

    def test_other_desk_can_disprove_the_original_order(self):
        rows, stats, _ = self.prepare("SSS-0", "before")
        plan = json.loads(rows[0]["plan"])
        self.assertEqual(plan["candidates"], 5)
        self.assertEqual(plan["question"], dict(side="right", jobs=[1, 2], interval=[1, 2]))
        self.assertEqual(stats["chosen"], stats["both_original"])
        self.assertEqual(stats["both_original"]["different"], 2)
        self.assertEqual(stats["both_new"]["none"], 1)
        # Five first-desk orders and 13 second-desk orders. If both desks
        # saved 1 before 2, five of the remaining 25 pairs are equal.
        self.assertEqual(stats["full"]["resolved_equal"], 5)
        self.assertEqual(stats["full"]["resolved_unequal"], 60)
        self.assertEqual(stats["chosen"]["open_equal"], 5)
        self.assertEqual(stats["chosen"]["open_unequal"], 20)
        self.assertEqual(stats["chosen"]["resolved_unequal"], 40)

    def test_witnesses_share_a_position_even_when_the_first_tie_moves(self):
        rows, stats, args = self.prepare("SSS-1", "together")
        self.assertEqual(stats["chosen_same_overlap"]["all"], 1)
        self.assertEqual(stats["chosen"]["positions"], 1)
        self.assertEqual(stats["full"]["positions"], 4)
        self.assertEqual([t["row"]["first"] for t in rows], [[1, 1], [1, 1], [2, 2], [1, 1]])
        self.assertEqual(
            [t["next_row"]["first"] for t in rows], [[1, 2], [1, 1], [2, 1], [1, None]]
        )
        self.assertEqual(
            [json.loads(t["result"])["updated"]["evidence"] for t in rows],
            ["different", "same", "different", "uncertain"],
        )
        for trial in rows:
            exercise(trial, *args)

    def test_three_outcomes_cover_fifteen_remaining_pairs(self):
        _, stats, _ = self.prepare("SSS-2", "before")
        chosen = stats["chosen"]
        self.assertEqual(chosen["two"], 1)
        self.assertEqual(chosen["open_equal"], 3)
        self.assertEqual(chosen["open_unequal"], 6)
        self.assertEqual(chosen["resolved_unequal"], 6)

    def test_wide_tie_merges_two_items(self):
        rows, stats, _ = self.prepare("sixteen", "together", 16)
        plan = json.loads(rows[0]["plan"])
        self.assertEqual(plan["candidates"], 119)
        self.assertEqual(plan["question"]["jobs"], [1, 3])
        self.assertEqual(plan["original"]["right"], schedules(15))
        self.assertEqual(plan["outcomes"]["together"]["right"], schedules(14))
        self.assertEqual(stats["full"]["positions"], 30)
        self.assertNotIn("open_equal", stats["chosen"])
