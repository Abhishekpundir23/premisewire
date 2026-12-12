"""Recheck every reported verdict without installing a model or downloading weights."""

import json
import unittest
from pathlib import Path

from experiments.local_trial import PARAPHRASES, REPORTS, WITHDRAW, combined, expected
from premisewire import parse
from premisewire.studio import sample


class TrialTest(unittest.TestCase):
    def test_reported_cases(self):
        p, _ = parse(sample("release"))
        for name, corpus in [("initial", REPORTS), ("paraphrases", PARAPHRASES)]:
            data = json.loads(
                (Path(__file__).resolve().parents[1] / "experiments" / f"{name}.json").read_text()
            )
            self.assertEqual(len({(c["pattern"], c["withdraw"]) for c in data["cases"]}), 101)
            for arm in ("direct", "classified_then_replayed", "typed_then_replayed"):
                rows = data["cases"]
                self.assertEqual(data[arm]["correct"], sum(r[arm] == r["expected"] for r in rows))
                self.assertEqual(data[arm]["invalid"], sum(r[arm] == "invalid" for r in rows))
                self.assertEqual(
                    data[arm]["false_supported"],
                    sum(r[arm] == "supported" and r["expected"] != "supported" for r in rows),
                )
            for row in data["cases"]:
                pat, withdraw = row["pattern"], row["withdraw"]
                self.assertEqual(row["expected"], expected(pat, withdraw))
                notes = [
                    (a, corpus[a][1 if v == "+" else 2])
                    for a, v in zip(corpus, pat, strict=True)
                    if v != "0"
                ]
                if withdraw:
                    notes.append((withdraw, WITHDRAW))
                for arm, key in (
                    ("classified_then_replayed", "labels"),
                    ("typed_then_replayed", "typed_labels"),
                ):
                    labels = {(a, t): v for a, t, v in data[key]}
                    self.assertEqual(row[arm], combined(p, notes, labels))
