"""Exercise the full scoring path using scripted letters, without inference or downloads."""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.transfer.predict import FILES, measure, verify_assets
from experiments.transfer.score import _decode_rows, metrics, score
from experiments.transfer.study import (
    LETTERS,
    MODELS,
    ORDERS,
    ROOT,
    compile_cases,
    fingerprint,
    schedule,
)
from premisewire.protocol import decode


def _gold_archive():
    records = {}
    for order in ORDERS:
        tasks, trials = schedule(order)
        key = {}
        for t in trials:
            key[t.direct.text] = LETTERS[t.direct.options.index(t.expected)]
            for task, gold in zip(t.extraction, t.labels, strict=True):
                key[task.text] = LETTERS[task.options.index(gold)]
        records[order] = measure(tasks, lambda prompt, key=key: (key[prompt], 17))
    return {
        "model": MODELS["1.7B"],
        "study": fingerprint(),
        "packages": {},
        "predictions": records,
    }


class StudyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = _gold_archive()

    def test_answer_key_replay_and_counts(self):
        report = score(self.archive)
        self.assertEqual(report["changes"], {"direct": 0, "replay": 0, "report_labels": 0})
        for order in ORDERS:
            result = report[order]
            self.assertEqual(result["checker_disagreements"], [])
            self.assertEqual(result["unique_extractions"], 227)
            self.assertEqual(result["label_matches"], 227)
            self.assertEqual(result["all_labels_correct"], 60)
            self.assertEqual(result["correct_despite_label_error"], 0)
            self.assertEqual(result["cost"]["direct"]["calls"], 60)
            self.assertEqual(result["cost"]["extract"]["calls"], 227)
            self.assertEqual(result["cost"]["extract"]["input_tokens"], 227 * 17)
            self.assertEqual(result["cohorts"]["disagreement"]["direct"]["total"], 9)
            for row in result["overall"].values():
                self.assertEqual(
                    row,
                    dict(
                        total=60,
                        correct=60,
                        answered=60,
                        non_support=45,
                        false_support=0,
                        invalid=0,
                        abstain=0,
                    ),
                )
        for row in report["agreement"].values():
            self.assertEqual(row["correct"], 60)

    def test_every_option_moves_and_answers_are_not_in_prompt_metadata(self):
        groups = decode((ROOT / "cases.json").read_bytes())
        primary, trials = compile_cases(groups, "primary")
        rotated, _ = compile_cases(groups, "rotated")
        self.assertEqual(len(primary), len(rotated))
        self.assertFalse(primary.keys() & rotated.keys())
        for a, b in zip(primary.values(), rotated.values(), strict=True):
            self.assertEqual(a.arm, b.arm)
            self.assertEqual(a.text.split("\nA =")[0], b.text.split("\nA =")[0])
            self.assertEqual(b.options, a.options[2:] + a.options[:2])
        for t in trials:
            for task in (t.direct, *t.extraction):
                self.assertNotIn(t.name, task.text)
            self.assertTrue(all(set(r) == {"id", "atom", "ref", "text"} for r in t.reports))
        # Non-input fields and a duplicated review must not create new prompts.
        extra = deepcopy(groups[0]["cases"][0])
        extra["id"] = "non_input"
        extra["reports"][0]["secret_test_marker"] = "withhold"
        groups[0]["cases"].append(extra)
        repeated, more = compile_cases(groups, "primary")
        self.assertEqual(repeated, primary)
        self.assertEqual(len(more), len(trials) + 1)
        extra["expected"] = "conflict" if extra["expected"] != "conflict" else "refuted"
        with self.assertRaisesRegex(ValueError, "gold mismatch"):
            compile_cases(groups, "primary")

    def test_score_invalid_and_abstained_without_dropping_cases(self):
        rows = [
            {"expected": "unknown", "got": value}
            for value in ("unknown", "supported", "invalid", "abstain")
        ]
        self.assertEqual(
            metrics(rows, "got"),
            dict(
                total=4, correct=1, answered=2, invalid=1, abstain=1, non_support=4, false_support=1
            ),
        )

    def test_reject_stale_incomplete_or_reordered_archives(self):
        for key, value in (("study", "changed"), ("model", {}), ("predictions", {})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                score(self.archive | {key: value})
        tasks, _ = schedule("primary")
        valid = self.archive["predictions"]["primary"]
        for bad in (valid[:-1], valid[::-1], valid[1:] + [valid[0]], valid + valid[:1]):
            with self.assertRaises(ValueError):
                _decode_rows(tasks, bad)
        for i, value in enumerate(("wrong", "AB", True, -1)):
            bad = deepcopy(valid)
            bad[0][i] = value
            with self.assertRaises(ValueError):
                _decode_rows(tasks, bad)

    def test_asset_pin_checked_without_loading_a_model(self):
        with TemporaryDirectory() as d:
            base = Path(d)
            for name in FILES:
                (base / name).write_bytes(b"placeholder")
            with self.assertRaisesRegex(ValueError, "pinned assets"):
                verify_assets(base, "0.6B")
