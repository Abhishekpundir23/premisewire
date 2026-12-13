"""Regress the frozen trials against archived measurements without a model install."""

import unittest
from hashlib import sha256
from unittest.mock import patch

from experiments.temporal.dashboard import payload
from experiments.temporal.score import load
from experiments.temporal.study import ARMS, MODELS, ROOT, TIMES, fingerprint, menu


class TemporalResultsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {k: ROOT / f"results-{k}.json" for k in ("0.6B", "1.7B")}
        cls.scores = {k: load(path) for k, path in cls.files.items()}

    def test_frozen_measurements(self):
        self.assertEqual(
            fingerprint(), "3111e1d331cc8242a46e19f5cb961178980077a2673f0be2b6df0a679a3811e4"
        )
        self.assertEqual(
            {k: sha256(p.read_bytes()).hexdigest() for k, p in self.files.items()},
            {
                "0.6B": "f945c8f65355e691675923b7e01a9d404e07edffc1fb3d286dcc3d6a0306654c",
                "1.7B": "39ddcad42b7ac622bcd0516df36c4c2c21d205c767825e5fed030efcba6eb400",
            },
        )
        for size, result in self.scores.items():
            self.assertEqual(result["model"], MODELS[size]["repo"])
            self.assertEqual((result["calls"], result["unique_prompts"]), (1440, 1440))
            self.assertEqual(len(result["cases"]), 48)

    def test_scored_counts_including_repeated_obsolete_reliance(self):
        for size, expected in {
            "0.6B": [(94, 82, 38, 35, 21, 32), (98, 84, 34, 32, 16, 39), (106, 171, 14, 22, 9, 74)],
            "1.7B": [
                (119, 86, 45, 23, 24, 45),
                (118, 107, 67, 6, 35, 63),
                (116, 154, 37, 11, 20, 76),
            ],
        }.items():
            result = self.scores[size]
            for arm, counts in zip(ARMS, expected, strict=True):
                then, now = (result["tasks"][time][arm] for time in TIMES)
                pairs = result["time_pairs"][arm]
                self.assertEqual(
                    (
                        then["correct"],
                        now["correct"],
                        now["false_reliance"],
                        now["escalated"],
                        pairs["obsolete_reliance"],
                        pairs["both_correct"],
                    ),
                    counts,
                )
                self.assertEqual(
                    (
                        now["cannot_rely"],
                        now["can_rely"],
                        pairs["formerly_reliable"],
                        pairs["changed"],
                    ),
                    (180, 60, 90, 150),
                )
                for task in (then, now):
                    self.assertEqual(sum(task["by_order"]), task["correct"])
                    self.assertEqual(sum(task["positions"].values()), 240)
                    self.assertEqual(
                        sum(sum(row.values()) for row in task["confusion"].values()), 240
                    )
        self.assertEqual(
            self.scores["1.7B"]["paired_with_json"]["current"]["prose"],
            dict(json_only=9, other_only=30, both=77, neither=124),
        )

    def test_explorer_matches_every_case_order_and_checkpoint(self):
        with patch("experiments.temporal.dashboard.load", side_effect=list(self.scores.values())):
            data = payload()
        for row in data["cases"]:
            self.assertEqual(row["menus"], [menu(row["key"], i) for i in range(5)])
            self.assertEqual(
                row["source"]["latest"] is None, row["availability"] == "authority_unreachable"
            )
        for size, result in self.scores.items():
            self.assertEqual(
                data["models"][size], {r["key"]: r["answers"] for r in result["cases"]}
            )
        example = data["cases"][44]
        self.assertEqual(
            (example["key"], example["historical"], example["current"]),
            ("zgpyvpaeau", "rely", "refresh"),
        )
        self.assertIn("RAIN", example["source"]["accepted"])
        self.assertIn("RING", example["source"]["latest"])
        choices = data["models"]["1.7B"][example["key"]]["current"]
        self.assertEqual(choices["prose"], ["rely"] * 5)
        self.assertEqual(choices["explicit"], ["refresh"] + ["rely"] * 4)
        with (
            patch("experiments.temporal.dashboard.load", return_value=self.scores["1.7B"]),
            self.assertRaisesRegex(ValueError, "checkpoint"),
        ):
            payload()
