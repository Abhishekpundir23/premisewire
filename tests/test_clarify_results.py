"""Check the archives, corrections and embedded projection without external models."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from experiments.clarify import demo
from experiments.clarify.score import load, score
from experiments.clarify.study import ROOT
from experiments.scope.study import MODELS


def payload(html):
    return html.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]


class ClarificationResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = {}
        cls.reports = {}
        for size, digest in {
            "0.6B": "aa0a887b5fedfb2a40a3a58a657f169214f61efb279f26af2c81530bc3b10df0",
            "1.7B": "14f5aba5d5e7fdd19b715478216c7cc9716a9d8fe28258661bc46f6e3b87d295",
        }.items():
            path = ROOT / f"results-{size}.json"
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise AssertionError("archived predictions changed")
            cls.archives[size] = load(path)
            cls.reports[size] = score(cls.archives[size])

    def test_heldout_pairs_and_study_binding(self):
        for size, paired in (("0.6B", (9, 3, 7, 29)), ("1.7B", (12, 16, 9, 11))):
            report = self.reports[size]
            self.assertEqual(report["model"], MODELS[size])
            self.assertEqual(
                report["study"], "efa3730b0c1ca8f7748c099c9f52c00c84f2e5abbf1b8a39abd04bfc05f6cf2b"
            )
            panel = report["panels"]["heldout"]
            self.assertEqual(
                panel["paired"],
                dict(zip(("both", "direct_only", "focused_only", "neither"), paired, strict=True)),
            )
            self.assertEqual(sum(panel["delta"].values()), paired[2] - paired[1])
            self.assertEqual(panel["rule_exact"], 30)
            self.assertEqual(panel["methods"]["direct"]["counts"]["tokens"], 33952)
            self.assertEqual(panel["methods"]["focused"]["counts"]["tokens"], 37600)
            self.assertFalse(report["passes"])

    def test_anchor_direction_is_visible(self):
        rows = [r for r in self.reports["1.7B"]["rows"] if r["split"] == "heldout"]
        for anchor, d, f in (("status", 5, 1), ("receipt", 1, 6)):
            switches = [r for r in rows if r["anchor"] == anchor and r["kind"] == "switch"]
            self.assertEqual(len(switches), 6)
            self.assertEqual(sum(r["direct"] == r["gold"] for r in switches), d)
            self.assertEqual(sum(r["focused"] == r["gold"] for r in switches), f)
        self.assertEqual(sum(r["focused"] == "status" for r in rows), 34)

    def test_host_replay_counts_keep_separate_denominators(self):
        for report in self.reports.values():
            for split, panel in report["panels"].items():
                for v in panel["methods"].values():
                    n = v["counts"]
                    a = v["agreement"]
                    outcomes = v["outcomes"]
                    self.assertEqual(n["questions"], 48 if split == "heldout" else 16)
                    self.assertEqual(sum(outcomes.values()), 4 * n["questions"])
                    self.assertEqual(outcomes["answered"], a["reads"])
                    self.assertEqual(a["correct"] + a["blocked_correct"], n["correct_actions"])
                    self.assertEqual(
                        a["wrong"] + a["blocked_wrong"] + a["stopped_action"],
                        n["questions"] - n["clarify"] - n["correct_actions"],
                    )
                    self.assertEqual(outcomes["cancelled"], n["questions"] // 4)
                    self.assertEqual(outcomes["unsupported"], n["questions"] // 4)
                    self.assertLessEqual(a["wrong_reads"], a["reads"])

    def test_only_primary_heldout_turns_displayed_with_exact_questions(self):
        report = self.reports["1.7B"]
        html = demo.render(self.archives["1.7B"])
        data = json.loads(payload(html))
        self.assertEqual(data["study"], report["study"])
        self.assertEqual(len(data["rows"]), 48)
        expected = [r for r in report["rows"] if r["split"] == "heldout"]
        for row, src in zip(data["rows"], expected, strict=True):
            self.assertEqual(
                row,
                {
                    k: src[k]
                    for k in (
                        "key",
                        "group",
                        "anchor",
                        "opening",
                        "reply",
                        "kind",
                        "gold",
                        "direct",
                        "focused",
                        "direct_question",
                        "focused_question",
                    )
                },
            )
        for marker in (
            "__DATA__",
            " src=",
            "https:",
            ".innerHTML",
            "localStorage",
            "sessionStorage",
            "fetch(",
        ):
            self.assertNotIn(marker, html)
        self.assertIn("default-src 'none'", html)
        for tag in ("style", "script"):
            body = html.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", html)

    def test_secondary_checkpoint_and_embedded_text(self):
        with self.assertRaisesRegex(ValueError, "primary checkpoint"):
            demo.render(self.archives["0.6B"])
        text = "The </script> reply"
        report = self.reports["1.7B"]
        row = next(r for r in report["rows"] if r["split"] == "heldout")
        with patch.dict(row, reply=text), patch.object(demo, "score", return_value=report):
            html = demo.render(None)
        self.assertEqual(html.count("</script>"), 2)
        self.assertEqual(json.loads(payload(html))["rows"][0]["reply"], text)
