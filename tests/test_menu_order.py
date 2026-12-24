"""Protocol invariants and end-to-end offline reconstruction."""

import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from experiments.menu_order import analyze as a
from experiments.menu_order import design as d
from experiments.menu_order.figure import render
from experiments.transfer import study


class Protocol(unittest.TestCase):
    def test_prompts_recover_original_and_rotate_independently(self):
        for name, offset in study.ORDERS.items():
            for original, old in zip(d.trials("original"), study.schedule(name)[1], strict=True):
                for task, reference in zip(
                    [original.direct, *original.extraction],
                    [old.direct, *old.extraction],
                    strict=True,
                ):
                    self.assertEqual(d.render(task, (offset, 0), "q17"), reference.text)
        direct = d.trials("new")[0].direct
        seen = set()
        for cell in d.DIRECT:
            prompt = d.render(direct, cell, "q17")
            seen.add(prompt)
            lines = prompt.split("\nAnswer one letter only.")[0].splitlines()[-5:]
            for i, line in enumerate(lines):
                token, text = line.split(" = ")
                self.assertEqual(token, d.LETTERS[(cell[1] + i) % 5])
                expected = d.meaning(direct, cell, d.LETTERS.index(token))
                self.assertEqual(text, study._DESCRIPTIONS[expected])
        self.assertEqual(len(seen), 25)

    def test_letter_and_position_controls(self):
        c = a.controls()
        self.assertEqual(a.contrasts(c["letter_D"]), {"relabel": 50, "move_pairs": 0})
        self.assertEqual(a.contrasts(c["fourth_row"]), {"relabel": 0, "move_pairs": 50})
        for m in range(5):
            self.assertEqual(c["letter_D"][m, 0], c["fourth_row"][m, 0])
        for i, fp, tp in [(0, 0, 0), (2, 45, 15)]:
            result = a.metrics([(t.expected, c["letter_D"][i, 0]) for t in d.trials("new")])
            self.assertEqual(
                (result["correct"], result["false_approvals"], result["true_approvals"]),
                (15, fp, tp),
            )

    def test_aggregation_maps_meanings_before_summing(self):
        task = d.trials("new")[0].direct
        for j, expected in enumerate(task.options):
            grid = {(m, 0): [int((i + m) % 5 == j) for i in range(5)] + [False] for m in range(5)}
            self.assertEqual(a.pooled(task, grid), expected)
        same = dict.fromkeys(d.CANONICAL, [0, 0, 0, 1, 0, True])
        self.assertEqual(a.pooled(task, same), "abstain")
        self.assertEqual(a.winner([0, 1, 0, 0, 1, True]), 1)

    def test_rejects_corrupt_data_and_wrong_prompt(self):
        row = ["key", 10, [[1, 2, 3, 4, 5, True]]]
        self.assertEqual(a.checked(row, "key", 1), (10, row[2]))
        for bad in (
            ["other", *row[1:]],
            ["key", False, row[2]],
            ["key", 10, []],
            ["key", 10, [[1] * 6]],
            ["key", 10, [[float("nan"), 1, 2, 3, 4, True]]],
        ):
            with self.assertRaises(ValueError):
                a.checked(bad, "key", 1)

    def test_archives_and_derived_files(self):
        for line in (d.ROOT / "SHA256SUMS").read_text().splitlines():
            expected, name = line.split("  ")
            self.assertEqual(
                hashlib.sha256((d.ROOT / name).read_bytes()).hexdigest(), expected, name
            )
        with tempfile.TemporaryDirectory() as temp:
            summary = a.export(d.ROOT / "raw", Path(temp))
            for name in ("cases.csv", "layouts.csv", "summary.json"):
                self.assertEqual(
                    (Path(temp) / name).read_bytes(), (d.ROOT / "results" / name).read_bytes(), name
                )
            with (Path(temp) / "cases.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 360)
            self.assertEqual(
                render(Path(temp) / "layouts.csv"),
                (d.ROOT / "results" / "approvals.svg").read_text(),
            )
            self.assertEqual(summary["q17"]["audit"]["extra"]["matches"], 300)
            self.assertEqual(summary["q17"]["audit"]["extra"]["serial_tie_robust"], 45)
            self.assertEqual(summary["smol"]["new"]["ineligible"]["sometimes"], 8)
            self.assertEqual(summary["q06"]["new"]["ineligible"]["sometimes"], 41)
            for model in d.MODELS:
                for corpus in d.CORPORA:
                    report = summary[model][corpus]
                    self.assertEqual(report["checker_disagreements"], [])
                    self.assertEqual(sum(report["ineligible"].values()), 45)
                    self.assertEqual(sum(report["eligible"].values()), 15)
            self.assertEqual(summary["q17"]["new"]["ineligible"]["sometimes"], 45)
            self.assertEqual(summary["q17"]["new"]["bootstrap_count_interval"], [45, 45])
