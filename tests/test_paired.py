"""Offline controls for the release trial."""

import unittest
from unittest.mock import patch

from experiments.paired import REPORTS, compare, dictionary_release, run
from premisewire import parse
from premisewire.studio import sample


class PairedTest(unittest.TestCase):
    def test_disagreement_and_writer_local_withdrawal(self):
        split = [("ci", "A"), ("reviewer", "A"), ("builder", "A"), ("qa", "B")]
        self.assertEqual(dictionary_release(split), "unknown")
        self.assertEqual(dictionary_release([*split, ("qa", "C")]), "supported")
        self.assertEqual(dictionary_release([*split, ("ci", "C")]), "refuted")
        self.assertEqual(dictionary_release([("ci", "A"), ("qa", "C")]), "invalid")

    def test_disputed_tests_do_not_hide_a_definite_blocker(self):
        split = [("qa", "A"), ("ci", "B"), ("builder", "B")]
        self.assertEqual(dictionary_release(split), "refuted")
        self.assertEqual(dictionary_release([*split, ("builder", "C")]), "unknown")

    def test_mismatch_and_false_release_are_visible(self):
        policy, _ = parse(sample("release"))
        # Deliberately misclassify the negative signing report.
        labels = [
            (writer, REPORTS[writer][2 if writer == "builder" else 1], "A") for writer in REPORTS
        ]
        with (
            patch("experiments.paired.cases", return_value=[("+++-", None)]),
            patch("experiments.paired.combined", return_value="refuted"),
        ):
            result = compare(policy, REPORTS, labels)
        self.assertEqual(result["dictionary"]["false_supported"], 1)
        self.assertEqual(result["premisewire"]["false_supported"], 0)
        self.assertEqual(
            result["disagreements"],
            [
                {
                    "pattern": "+++-",
                    "withdraw": None,
                    "expected": "refuted",
                    "premisewire": "refuted",
                    "dictionary": "supported",
                }
            ],
        )

    def test_all_published_predictions(self):
        result = run()
        self.assertEqual(result["pairs"], 404)
        self.assertEqual(result["disagreements"], 0)
        expected = {
            ("initial", "labels"): (8, 93),
            ("initial", "typed_labels"): (101, 0),
            ("paraphrases", "labels"): (6, 95),
            ("paraphrases", "typed_labels"): (101, 0),
        }
        for group in result["groups"]:
            self.assertEqual(group["pairs"], 101)
            correct, invalid = expected.pop((group["corpus"], group["predictions"]))
            for engine in ("premisewire", "dictionary"):
                self.assertEqual(
                    group[engine],
                    {"correct": correct, "invalid": invalid, "false_supported": 0},
                )
        self.assertFalse(expected)
