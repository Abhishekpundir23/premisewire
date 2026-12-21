import unittest
from copy import deepcopy

from experiments.journal_brief.language import (
    ARMS,
    LETTERS,
    MODELS,
    PACKAGES,
    fingerprint,
    schedule,
    score,
)


class BriefLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = schedule()
        name = next(iter(MODELS))
        cls.archive = dict(
            checkpoint=name,
            model=MODELS[name],
            packages=PACKAGES,
            study=fingerprint(cls.tasks),
            predictions=[[task.key, "A", 100] for task in cls.tasks],
        )

    def test_frozen_schedule(self):
        self.assertEqual(
            self.archive["study"],
            "7a2686e9ef1ca12c58970dbb2b938adeab4abe17bb7ca0b06384373eec3795d0",
        )
        self.assertEqual(len(self.tasks), 432)
        self.assertEqual([t.key for t in self.tasks], sorted({t.key for t in self.tasks}))

    def test_position_bias(self):
        results = score(self.archive)["arms"]
        self.assertEqual(set(results), set(ARMS))
        for arm in results.values():
            self.assertEqual(
                arm,
                dict(
                    total=144,
                    correct=24,
                    all_orders=0,
                    input_tokens=14400,
                    mean_tokens_milli=100000,
                    letters={"A": 144},
                    false_assurance=32,
                    missing_evidence=32,
                    missed_gap=20,
                    wrong_current=40,
                    unnecessary_escalation=32,
                ),
            )

    def test_perfect_and_single_missed_rotation(self):
        archive = deepcopy(self.archive)
        for task, row in zip(self.tasks, archive["predictions"], strict=True):
            (row[1],) = [letter for letter in LETTERS if task.decode(letter) == task.gold]
        for result in score(archive)["arms"].values():
            self.assertEqual((result["correct"], result["all_orders"]), (144, 24))
            self.assertEqual(result["letters"], dict.fromkeys(LETTERS, 24))
        row = archive["predictions"][0]
        row[1] = "B" if row[1] == "A" else "A"
        for arm, result in score(archive)["arms"].items():
            errors = int(arm == self.tasks[0].arm)
            self.assertEqual((result["correct"], result["all_orders"]), (144 - errors, 24 - errors))

    def test_reject_different_inputs(self):
        rows = self.archive["predictions"]
        for change in [
            dict(study=""),
            dict(packages={}),
            dict(model={}),
            dict(predictions=rows[:-1]),
            dict(predictions=rows + rows[:1]),
            dict(predictions=[rows[1], *rows[1:]]),
        ]:
            with self.assertRaises(ValueError):
                score({**self.archive, **change})
        for letter, count in (("A ", 1), ("AB", 1), ("G", 1), ("A", True), ("A", 1025)):
            with self.assertRaises(ValueError):
                score(dict(self.archive, predictions=[[rows[0][0], letter, count], *rows[1:]]))
