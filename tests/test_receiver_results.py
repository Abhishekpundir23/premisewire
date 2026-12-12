"""Replay the archived single-token choices without the model runtime."""

import unittest
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from experiments.receiver.score import score
from experiments.receiver.study import ARMS, MODELS, fingerprint, questions, schedule
from premisewire.protocol import decode

_ROOT = Path(__file__).resolve().parents[1] / "experiments" / "receiver"
_STUDY = "18eaa5e9e62a86fa9b841f429cc08abbb28c6968c1849c205d7963398b5b1627"
_HASHES = {
    "0.6B": "13730893a45dc0cdf8168623ea1e42de1fcdba6a8709156c06f1ea2cc998e363",
    "1.7B": "86f5d60ebda762cdef84e45a52c4d0caac810ce56f7d2ed6e18099ca3eef7d36",
}
# Pooled correct, missed review, false support, abstain, unstable cases,
# balanced correct, prompt tokens. Rows follow history, trace, summary, MCP.
_TOTALS = {
    "0.6B": (
        (76, 219, 162, 14, 60, 12, 167130),
        (73, 282, 210, 5, 5, 12, 61722),
        (107, 158, 134, 4, 60, 12, 63096),
        (79, 278, 207, 1, 6, 12, 116844),
    ),
    "1.7B": (
        (80, 255, 188, 2, 36, 12, 167130),
        (85, 230, 207, 4, 42, 12, 61722),
        (103, 237, 184, 1, 26, 15, 63096),
        (79, 252, 202, 0, 37, 12, 116844),
    ),
}


class ReceiverResultsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = {}
        cls.outputs = {}
        for size in MODELS:
            raw = (_ROOT / f"results-{size}.json").read_bytes()
            if sha256(raw).hexdigest() != _HASHES[size]:
                raise ValueError(f"archive changed for {size}")
            cls.archives[size] = decode(raw)
            cls.outputs[size] = score(cls.archives[size])

    def test_frozen_design_and_all_outcomes(self):
        self.assertEqual(fingerprint(), _STUDY)
        for size, result in self.outputs.items():
            self.assertEqual(result["model"], MODELS[size]["repo"])
            self.assertEqual(result["followup"], result["conventional"])
            self.assertEqual(result["followup"]["correct"], 60)
            for arm, expected in zip(ARMS, _TOTALS[size], strict=True):
                report = result["arms"][arm]
                pooled = report["pooled"]
                counts = tuple(
                    pooled[k] for k in ("correct", "missed_review", "false_support", "abstain")
                )
                self.assertEqual(
                    (
                        *counts,
                        report["unstable"],
                        report["balanced"]["correct"],
                        report["cost"]["tokens"],
                    ),
                    expected,
                    (size, arm),
                )
                self.assertEqual(sum(r["correct"] for r in report["by_order"]), pooled["correct"])
                self.assertEqual(report["cost"]["calls"], 360)
                self.assertEqual(sum(report["positions"].values()), 360)

    def test_paired_single_calls(self):
        for size, (left, right) in {"0.6B": (13, 47), "1.7B": (8, 26)}.items():
            result = self.outputs[size]
            self.assertEqual(
                result["paired_with_trace"]["summary"], dict(trace_only=left, other_only=right)
            )
            self.assertEqual(
                result["arms"]["trace"]["pooled"]["correct"]
                - result["arms"]["summary"]["pooled"]["correct"],
                left - right,
            )

    def test_repeated_records_and_token_counts(self):
        tasks = schedule(questions())
        tokens = {}
        for archive in self.archives.values():
            repeats = defaultdict(list)
            for task, (_, logits, count, _) in zip(tasks, archive["predictions"], strict=True):
                self.assertEqual(tokens.setdefault(task.text, count), count)
                repeats[task.arm, task.text].append(logits)
            self.assertEqual(len(repeats), 360 + 162 + 162 + 360)
            for scores in repeats.values():
                self.assertTrue(all(row == scores[0] for row in scores))
