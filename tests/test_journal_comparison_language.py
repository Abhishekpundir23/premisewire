import unittest
from copy import deepcopy

from experiments.journal_comparison.language import MODELS, PACKAGES, fingerprint, schedule
from experiments.journal_comparison.score import score


class ComparisonReportingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tasks = schedule()
        cls.answers = {t.key: t.gold for t in tasks}
        name = next(iter(MODELS))
        cls.record = dict(
            study=fingerprint(tasks),
            checkpoint=name,
            model=MODELS[name],
            packages=PACKAGES,
            predictions=[[k, v, 10, 2, "stop"] for k, v in sorted(cls.answers.items())],
        )

    def test_study_and_reused_answers_are_bound(self):
        self.assertEqual(
            self.record["study"], "8bf30baa74a582251208e8f6813e142633d3783e8a8c3dabc928db92381476b5"
        )
        result = score(self.record)
        self.assertEqual(result["prompts"], 252)
        for view, r in result["views"].items():
            self.assertEqual(r["unique"], 192 if view == "log" else 30)
            self.assertEqual(r["correct"], 192)
            self.assertEqual(r["perfect"], 32)
            self.assertEqual((r["split_correct"], r["split"]), (42, 42))
            self.assertEqual((r["input_tokens"], r["output_tokens"]), (1920, 384))

    def test_fixed_word_reports_fails_on_opposite_or_unsure_cases(self):
        archive = deepcopy(self.record)
        for row in archive["predictions"]:
            row[1] = " Same\n"
        for view in score(archive)["views"].values():
            self.assertEqual(
                (view["correct"], view["false_match"], view["overconfident"]), (66, 93, 33)
            )
            self.assertEqual(view["invalid"], 0)
            self.assertEqual(view["false_alarm"], 0)
            self.assertEqual(view["labels"], dict(same=192))

    def test_incomplete_or_extra_text_is_invalid_even_when_label_appears(self):
        archive = deepcopy(self.record)
        for i, row in enumerate(archive["predictions"]):
            if i % 2:
                row[1] += "."
            else:
                row[-2:] = [8, "length"]
        for view in score(archive)["views"].values():
            self.assertEqual(view["invalid"], 192)
            self.assertEqual((view["correct"], view["perfect"]), (0, 0))

    def test_reject_broken_archives(self):
        rows = self.record["predictions"]
        for patch in (
            dict(model={}),
            dict(study="wrong"),
            dict(checkpoint=None),
            dict(extra=True),
            dict(predictions=rows[1:]),
            dict(predictions=[rows[0], *rows]),
            dict(predictions=[rows[1], *rows[1:]]),
        ):
            with self.assertRaises(ValueError):
                score({**self.record, **patch})
        for i, value in (
            (1, None),
            (2, True),
            (2, 2049),
            (3, 0),
            (3, 9),
            (4, "length"),
            (4, "truncated"),
        ):
            broken = deepcopy(self.record)
            broken["predictions"][0][i] = value
            with self.assertRaises(ValueError):
                score(broken)
