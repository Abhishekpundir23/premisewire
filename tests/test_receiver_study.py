"""Check the experimental design and scorer without loading a model."""

import unittest
from collections import Counter, defaultdict
from dataclasses import replace
from unittest.mock import patch

from experiments.receiver.predict import measure
from experiments.receiver.score import _validate, score
from experiments.receiver.study import (
    ACTIONS,
    ARMS,
    LETTERS,
    MODELS,
    PACKAGES,
    fingerprint,
    questions,
    schedule,
)


class ReceiverStudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qs = questions()
        cls.gold = {q.key: q.expected for q in cls.qs}
        cls.tasks = schedule(cls.qs)

    def test_labels_hidden_and_choice_positions_balanced(self):
        tasks = self.tasks
        self.assertEqual(len(tasks), 1440)
        self.assertEqual(len({t.key for t in tasks}), 1440)
        self.assertEqual(
            tasks,
            schedule([replace(q, expected="hidden", status="hidden") for q in self.qs]),
        )
        slots = defaultdict(Counter)
        texts = {}
        for task in tasks:
            self.assertNotRegex(task.text, r"\br\d{4}\b")
            self.assertIn("Answer one letter only.", task.text)
            for index, label in enumerate(task.options):
                slots[task.case, task.arm, label][index] += 1
                self.assertIn(f"\n{LETTERS[index]} = {label.title()} ", task.text)
            label = self.gold[task.case]
            self.assertEqual(texts.setdefault(task.text, label), label)
        self.assertEqual(len(slots), 60 * 4 * 6)
        self.assertTrue(all(counts == dict.fromkeys(range(6), 1) for counts in slots.values()))
        for i in range(6):
            for subset in (
                tasks[240 * i : 240 * (i + 1)],
                [t for t in tasks if t.rotation == i],
            ):
                self.assertEqual(Counter(t.arm for t in subset[::4]), dict.fromkeys(ARMS, 15))
        for arm, distinct in zip(ARMS, (360, 162, 162, 360), strict=True):
            self.assertEqual(len({t.text for t in tasks if t.arm == arm}), distinct)

    def archive(self, get_scores):
        return {
            "study": fingerprint(),
            "model": MODELS["1.7B"],
            "packages": PACKAGES,
            "host_us": {q.key: q.host_us for q in self.qs},
            "predictions": [[t.key, get_scores(t, self.gold[t.case]), 100, 22] for t in self.tasks],
        }

    def read(self, data):
        with patch("experiments.receiver.score.questions", return_value=self.qs):
            return score(data)

    def test_fixed_position_bias_and_correct_semantic_signal(self):
        def biased(task, label):
            return [
                20 * (i == 0) + int(a == label and task.arm == "summary")
                for i, a in enumerate(task.options)
            ]

        out = self.read(self.archive(biased))
        self.assertEqual(out["followup"], out["conventional"])
        self.assertEqual(out["followup"]["correct"], 60)
        for arm, data in out["arms"].items():
            self.assertEqual(data["positions"], {"A": 360})
            self.assertEqual(data["unstable"], 60)
            self.assertEqual(data["all_correct"], 0)
            self.assertEqual(data["cost"]["tokens"], 36000)
            self.assertEqual(data["cost"]["total_us"], 7920)
            pooled = data["pooled"]
            self.assertEqual(pooled["correct"], 60)
            self.assertEqual(pooled["abstain"], 60)
            self.assertEqual(pooled["missed_review"], 48)
            self.assertEqual(pooled["review_required"], 288)
            self.assertEqual(pooled["false_support"], 72)
            self.assertEqual(pooled["unsupported"], 216)
            self.assertEqual(data["balanced"]["correct" if arm == "summary" else "abstain"], 60)

    def test_oracle_and_ties_on_single_calls(self):
        def oracle(task, label):
            if task.arm == "history":
                return [5, 0, 0, 0, 5, 0]
            return [int(a == label) for a in task.options]

        out = self.read(self.archive(oracle))
        self.assertEqual(out["arms"]["history"]["positions"], {"-": 360})
        self.assertEqual(out["arms"]["history"]["pooled"]["abstain"], 360)
        self.assertEqual(out["paired_with_trace"]["history"], {"trace_only": 360, "other_only": 0})
        for arm in ("summary", "mcp", "trace"):
            data = out["arms"][arm]
            self.assertEqual(data["all_correct"], 60)
            self.assertEqual(data["unstable"], 0)
            self.assertEqual(data["positions"], dict.fromkeys(LETTERS, 60))
            self.assertTrue(all(item["correct"] == 60 for item in data["by_order"]))

    def test_archive_binding_and_measurements(self):
        data = self.archive(lambda t, y: [1] * len(ACTIONS))
        rows = data["predictions"]
        _validate(data, self.qs, self.tasks)
        for changed in (
            {"extra": 1},
            {"study": ""},
            {"packages": {}},
            {"model": {}},
            {"host_us": {}},
            {"predictions": rows[:-1]},
            {"predictions": rows[::-1]},
            {"host_us": data["host_us"] | {self.qs[0].key: {"extra": 3}}},
        ):
            with self.assertRaises(ValueError):
                _validate(data | changed, self.qs, self.tasks)
        for i, value in ((0, ""), (1, [True] * 6), (1, [0] * 7), (1, [2**53] * 6), (2, 0), (3, -1)):
            first = rows[0].copy()
            first[i] = value
            with self.assertRaises(ValueError):
                _validate(data | {"predictions": [first, *rows[1:]]}, self.qs, self.tasks)
        task = self.tasks[0]
        (item,) = measure([task], lambda s: ([-2.5] * 6, len(s)))
        self.assertEqual(item[:3], [task.key, [-2500000] * 6, len(task.text)])
        self.assertGreaterEqual(item[-1], 0)
