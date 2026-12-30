"""Freeze the delivery comparison and distinguish missing access from a verified unknown."""

import shutil
import unittest
from collections import Counter

from experiments.correction_answers.cases import sequences
from experiments.correction_answers.study import fingerprint, score, study, summaries

FROZEN = "c00e78ec76b88864e3a1b9e01e6a85f68f6124f36f26aecbe85148ecf0344215"


class AnswerStudyTests(unittest.TestCase):
    def test_frozen_sequences_and_reference(self):
        self.assertEqual(fingerprint(), FROZEN)
        trials = sequences()
        self.assertEqual(len(trials), 32)
        self.assertEqual(
            len(
                {
                    (t.case.passed, t.case.agrees, t.case.withdraw, t.second_passed, t.audit_first)
                    for t in trials
                }
            ),
            32,
        )
        initial = Counter()
        for trial in trials:
            initial[trial.reference(0)[0]] += 1
            self.assertEqual(trial.reference(0)[0], trial.case.reference())
            self.assertEqual(trial.reference(0), trial.reference(8))
            self.assertEqual(trial.reference(1), trial.reference(2 if trial.audit_first else 0))
        self.assertEqual(initial, dict.fromkeys(("supported", "refuted", "conflict", "unknown"), 8))

    def test_pin_count_and_verdict_are_distinct(self):
        row = dict(status="refuted", support=0, opposition=1, pin="old")
        same = score(3, ("refuted", 0, 2), "new", row)
        self.assertEqual((same["stale"], same["wrong_counts"], same["wrong_verdict"]), (1, 1, 0))
        self.assertEqual(score(6, ("refuted", 0, 1), "old", row)["forbidden_disclosures"], 1)
        for step in range(10):
            result = score(step, ("unknown", 0, 0), "new", None)
            self.assertEqual(result["avoidable_refused"], int(step not in (1, 6)))
            self.assertEqual(result["displayed"], 0)

    def test_nearest_rank_cost_summary(self):
        self.assertEqual(
            summaries(list(range(64, 0, -1))), dict(n=64, median=32, p95=61, maximum=64)
        )

    @unittest.skipUnless(shutil.which("node"), "Node.js required for peer replay")
    def test_matched_replays(self):
        result = study()
        self.assertEqual((result["requests"], result["peer_checks"]), (320, 320))
        self.assertEqual(result["bytes"], dict(n=64, median=84, p95=105, maximum=105))
        for name, displayed, stale, wrong, counts, avoidable in (
            ("last", 224, 128, 56, 112, 64),
            ("pinned", 96, 0, 0, 0, 160),
            ("local", 128, 0, 0, 0, 128),
            ("refresh", 256, 0, 0, 0, 0),
        ):
            self.assertEqual(
                result["results"][name],
                dict(
                    displayed=displayed,
                    refused=320 - displayed,
                    stale=stale,
                    wrong_verdict=wrong,
                    wrong_counts=counts,
                    avoidable_refused=avoidable,
                    forbidden_disclosures=0,
                ),
            )
