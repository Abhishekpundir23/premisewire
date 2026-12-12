"""Reconstruct both published synthetic archives without any model or network."""

import hashlib
import json
import unittest
from unittest.mock import patch

from experiments.transfer.explorer import records, render
from experiments.transfer.score import score
from experiments.transfer.study import ROOT, fingerprint
from premisewire.protocol import decode

_DIGEST = "94956eeaaf8b79379d2c384c0e57d80273a9abbcc0964d1b7b20e2a27f7cb4c6"
_ARCHIVES = {
    "0.6B": "7ff4abc8128a20343c69e772036b6cc09c7f375d60d5cdfb1c2cef0e2d1d83c4",
    "1.7B": "1a2b62f50f052adae608a438ee6a6bb5fd783f0469fbfeeb5f5890ee4ecfeaba",
}


class FrozenTransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {}
        for model in _ARCHIVES:
            data = (ROOT / f"results-{model}.json").read_bytes()
            if hashlib.sha256(data).hexdigest() != _ARCHIVES[model]:
                raise AssertionError("frozen model archive changed")
            cls.runs[model] = score(decode(data))

    def test_all_published_guesses_score_against_the_frozen_study(self):
        self.assertEqual(fingerprint(), _DIGEST)
        # direct correct, direct false approvals, replay correct, replay false
        # approvals, replay invalid, replay abstain, report-level correct
        expected = {
            ("0.6B", "primary"): (15, 0, 22, 7, 1, 7, 128),
            ("0.6B", "rotated"): (14, 42, 23, 10, 1, 0, 129),
            ("1.7B", "primary"): (15, 0, 30, 3, 6, 10, 140),
            ("1.7B", "rotated"): (15, 45, 30, 3, 11, 1, 161),
        }
        for (model, order), gold in expected.items():
            with self.subTest(model=model, order=order):
                result = self.runs[model][order]
                direct, checked = result["overall"]["direct"], result["overall"]["replay"]
                self.assertEqual(result["overall"]["conventional"], checked)
                self.assertEqual(result["checker_disagreements"], [])
                self.assertEqual(
                    (
                        direct["correct"],
                        direct["false_support"],
                        checked["correct"],
                        checked["false_support"],
                        checked["invalid"],
                        checked["abstain"],
                        result["label_matches"],
                    ),
                    gold,
                )
                for arm, n, tokens in (("direct", 60, 22568), ("extract", 227, 28012)):
                    cost = result["cost"][arm]
                    self.assertEqual((cost["calls"], cost["input_tokens"]), (n, tokens))
                    self.assertGreater(cost["total_us"], 0)
                self.assertEqual(
                    result["correct_despite_label_error"] + result["all_labels_correct"],
                    checked["correct"],
                )

    def test_matching_verdict_does_not_guarantee_stable_interpretations(self):
        small = self.runs["0.6B"]
        large = self.runs["1.7B"]
        self.assertEqual(small["changes"], dict(direct=56, replay=17, report_labels=58))
        self.assertEqual(large["changes"], dict(direct=60, replay=36, report_labels=78))
        self.assertEqual(large["hidden_splits"], ["r2976", "r3820"])
        self.assertEqual(large["agreement"]["mixed"]["answered"], 19)
        self.assertEqual(large["agreement"]["mixed"]["correct"], 15)
        self.assertEqual(small["agreement"]["mixed"]["false_support"], 6)
        self.assertEqual(large["mixed_histories"] + small["mixed_histories"], 336)

    def test_preview_replays_counterfactuals_without_changing_observations(self):
        data = records()
        original = data["runs"]["0.6B"]["r7921"]["primary"]
        self.assertEqual(original["labels"], ["yes"] * 4)
        self.assertEqual(original["replay"], "supported")
        self.assertEqual(
            original["preview"],
            {
                "wrong": [0, 2],
                "smallest": 3,
                "outcomes": ["supported", "supported", "supported", "unknown"],
            },
        )
        for reviews in data["runs"].values():
            for item in reviews.values():
                for order in ["primary", "rotated"]:
                    baseline = item[order]
                    preview = baseline["preview"]
                    outcomes = preview["outcomes"]
                    self.assertEqual(outcomes[0], baseline["replay"])
                    self.assertEqual(outcomes[-1], item["expected"])
                    self.assertEqual(len(outcomes), 2 ** len(preview["wrong"]))
                    minimum = min(
                        i.bit_count() for i, v in enumerate(outcomes) if v == item["expected"]
                    )
                    self.assertEqual(preview["smallest"].bit_count(), minimum)
                    self.assertEqual(outcomes[preview["smallest"]], item["expected"])

    def test_html_keeps_report_text_inside_the_data_element(self):
        sample = {"report": "</script><em>an observation</em>"}
        with patch("experiments.transfer.explorer.records", return_value=sample):
            html = render()
        embedded = html.split('id="records" type="application/json">')[1].split("</script>")[0]
        self.assertNotIn("<", embedded)
        self.assertEqual(json.loads(embedded), sample)
