"""Paired scoring with exact-text reuse and deliberately constructed selections."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from experiments.interval.predict import encode
from experiments.interval.score import _validate, score, validate_report
from experiments.interval.study import MODELS, ORDERS, PACKAGES, design, evidence, schedule
from premisewire import WireError


class Study(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = design()
        key, records, tasks, texts = cls.frozen
        cls.by_key = {r.key: r for r in records}
        selected = {}
        for t in tasks:
            # Perfect table reading, other arms always choose unknown.
            gold = cls.by_key[t.case].truth[t.question] if t.arm == "events" else "unknown"
            choice = ORDERS[t.order].index(gold)
            selected[t.key] = [int(i == choice) for i in range(3)]
        cls.archive = dict(
            study=key,
            model=MODELS["1.7B"],
            packages=PACKAGES,
            predictions=[[k, selected[k], 7, 11] for k in texts],
        )

    def test_schedule_is_blind_and_denied_histories_are_absent(self):
        _, records, tasks, prompts = self.frozen
        self.assertEqual((len(tasks), len(prompts)), (2016, 1536))
        self.assertEqual(list(prompts), sorted(prompts))
        self.assertEqual({t.case for t in tasks}, {r.key for r in records if r.grant == "both"})
        for r in records:
            if r.grant != "both":
                with self.assertRaises(WireError):
                    evidence(r, "jobs")
        for task in tasks:
            self.assertNotIn(task.case, task.text)
        blind = [replace(r, scenario="REDACTED", truth={}) for r in records]
        self.assertEqual(schedule(blind), tasks)
        dev = {t.key for t in tasks if self.by_key[t.case].split == "dev"}
        self.assertEqual(
            {t.arm for t in tasks if self.by_key[t.case].split == "test" and t.key in dev}, {"ends"}
        )

    def test_pairs_require_four_correct_and_denominators_count_reused_prompts(self):
        with patch("experiments.interval.score.design", return_value=self.frozen):
            report = score(self.archive, details=True)
            self.assertIs(validate_report(report), report)
            self.assertEqual(report["pairs"]["test"], dict(jobs=0, plain=0, events=24, ends=0))
            self.assertEqual(
                report["paired"]["test"]["jobs"],
                dict(only_events=24, only_other=0, both=0, neither=0),
            )
            summary = report["summary"]["test"]
            self.assertEqual(summary["events"]["continuous"]["correct"], 144)
            row = summary["ends"]["continuous"]
            self.assertEqual(
                [
                    row[k]
                    for k in ("robust", "abstain", "missed", "withheld", "tokens", "median_us")
                ],
                [15, 144, 48, 54, 1008, 11],
            )
            report["pairs"]["test"]["jobs"] = 1
            with self.assertRaises(ValueError):
                validate_report(report)
            r = next(
                t
                for t in self.frozen[2]
                if t.arm == "events"
                and t.question == "continuous"
                and self.by_key[t.case].scenario == "recovered1"
                and self.by_key[t.case].block == 1
            )
            rows = [
                [k, [3, 3, 0] if k == r.key else logits, t, u]
                for k, logits, t, u in self.archive["predictions"]
            ]
            changed = score(dict(self.archive, predictions=rows))
            self.assertEqual(changed["pairs"]["test"]["events"], 23)
            row = changed["summary"]["test"]["events"]["continuous"]
            self.assertEqual((row["missed"], row["flips"], row["ties"]), (1, 1, 1))

    def test_rejects_incomplete_swapped_or_impossible_records(self):
        key, _, _, texts = self.frozen
        rows = self.archive["predictions"]
        k, logits, tokens, us = rows[0]
        for bad in [
            dict(extra=0),
            dict(model={}),
            dict(study="x"),
            dict(packages={}),
            dict(predictions=rows[1:]),
            dict(predictions=rows[::-1]),
        ]:
            with self.assertRaises(ValueError):
                _validate(self.archive | bad, key, texts)
        for bad in [
            [k, [True, 1, 0], tokens, us],
            [k, logits, 0, us],
            [k, logits, 1025, us],
            [k, logits, tokens, False],
            [k],
        ]:
            with self.assertRaises(ValueError):
                _validate(self.archive | dict(predictions=[bad, *rows[1:]]), key, texts)

    def test_disallow_ambiguous_or_multitoken_labels_and_truncation(self):
        class Tokenizer:
            def encode(self, text, add_special_tokens):
                return [ord(text[-1])] if text.startswith(" ") else list(range(len(text)))

        self.assertEqual(encode(Tokenizer(), {"k": "a"}), ([65, 66, 67], {"k": [0]}))
        with self.assertRaises(ValueError):
            encode(Tokenizer(), {"k": "x" * 1025})
        with patch.object(Tokenizer, "encode", return_value=[1]), self.assertRaises(ValueError):
            encode(Tokenizer(), {})
        with patch.object(Tokenizer, "encode", return_value=[1, 2]), self.assertRaises(ValueError):
            encode(Tokenizer(), {})
