"""Exercise both readers without requiring an inference runtime or weights."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from experiments.build_actions import forced, language, score
from experiments.build_actions.__main__ import reference
from experiments.build_actions.cases import cases
from experiments.build_reopen.__main__ import raw


class Scoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = next(cases())
        # Use the reference packet to keep unit tests independent of the full schedule.
        cls.tasks = []
        for rotation in range(6):
            menu = reference(cls.sample["case"], cls.sample["trial"], rotation)
            for view in language.VIEWS:
                text = language.render(menu["facts"], menu["options"], view)
                cls.tasks.append(
                    language.Task(
                        cls.sample["name"],
                        view,
                        rotation,
                        tuple(menu["options"]),
                        cls.sample["gold"],
                        raw(menu),
                        text,
                    )
                )
        cls.rows = sorted(cls.tasks, key=lambda t: t.key)
        cls.meta = dict(
            checkpoint="0.6B", model=language.MODELS["0.6B"], packages=language.PACKAGES
        )
        cls.original = dict(
            **cls.meta,
            study=language.fingerprint(cls.tasks),
            predictions=[[t.key, " A\n", 100, 2, "stop", 10] for t in cls.rows],
        )

    def test_normal_stop_with_single_trimmed_letter_only(self):
        record = deepcopy(self.original)
        rows = record["predictions"]
        for row, replacement in zip(rows, ["", "a", "Ａ", "A keep", "AA", "G"], strict=False):
            row[1] = replacement
        rows[6][3:5] = [8, "length"]
        answers = score.read(record, self.tasks)
        self.assertEqual([answers[t.key][0] for t in self.rows], ["invalid"] * 7 + ["A"] * 5)

    def test_cannot_skip_reorder_or_change_metadata(self):
        rows = self.original["predictions"]
        for changes in (
            dict(model={}),
            dict(packages={}),
            dict(study=""),
            dict(extra=None),
            dict(checkpoint="1.7B"),
            dict(predictions=rows[1:]),
            dict(predictions=rows[::-1]),
        ):
            with self.assertRaises(ValueError):
                score.read(dict(self.original, **changes), self.tasks)
        for field, value in enumerate(("?", None, True, 9, "length", -1)):
            changed = deepcopy(self.original)
            changed["predictions"][0][field] = value
            with self.assertRaises(ValueError):
                score.read(changed, self.tasks)

    def test_changing_order_changes_the_action_of_a_fixed_letter(self):
        record = dict(
            **self.meta,
            diagnostic=forced.diagnostic(self.tasks),
            ranks=[[t.key, "A", False, 23] for t in self.rows],
        )
        for module, data in ((score, self.original), (forced, record)):
            with (
                patch.object(module, "schedule", return_value=self.tasks),
                patch.object(module, "cases", return_value=[self.sample]),
            ):
                result = module.score(data)
                self.assertEqual(result["paired"]["both"], 1)
                self.assertEqual(result["paired"]["neither"], 5)
                for group in result["views"].values():
                    self.assertEqual(group["correct"], 1)
                    self.assertEqual(group["read"], 1)
                    self.assertEqual(group["varies"], 1)
                    self.assertEqual(group["perfect"], 0)
                with self.assertRaises(ValueError):
                    module.score(record if module is score else self.original)

    def test_cannot_substitute_or_truncate_forced_ranking(self):
        record = dict(
            **self.meta,
            diagnostic=forced.diagnostic(self.tasks),
            ranks=[[t.key, "A", False, 23] for t in self.rows],
        )
        with (
            patch.object(forced, "schedule", return_value=self.tasks),
            patch.object(forced, "cases", return_value=[self.sample]),
        ):
            for field, value in enumerate(("wrong", "AB", 1, False)):
                changed = deepcopy(record)
                changed["ranks"][0][field] = value
                with self.assertRaises(ValueError):
                    forced.score(changed)
            with self.assertRaises(ValueError):
                forced.score(dict(record, ranks=record["ranks"][:-1]))
