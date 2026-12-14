"""Replay the two registered archives and the offline review page without inference."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from experiments.intent import review
from experiments.intent.score import load, score
from experiments.intent.study import ROOT
from experiments.scope.study import MODELS


def payload(html):
    return html.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]


class IntentArchives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archives = {}
        cls.reports = {}
        for size, digest in {
            "0.6B": "f857016453aa6c9ccdc7b810edb601a3e5005920af65ebce2af789dd54280a0d",
            "1.7B": "ae59daff8b9f998d1a1d75465e4a20e38f0b245946b30b52dcd72ecaa8561e41",
        }.items():
            path = ROOT / f"results-{size}.json"
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise AssertionError("recorded trial changed")
            cls.archives[size] = load(path)
            cls.reports[size] = score(cls.archives[size])

    def test_archive_identity_and_paired_decisions(self):
        for size, paired in (("0.6B", (7, 5, 11, 25)), ("1.7B", (7, 15, 12, 14))):
            report = self.reports[size]
            self.assertEqual(report["model"], MODELS[size])
            self.assertEqual(
                report["study"], "0a5b3b5098a018d8f066d290c7e3e026aee4a81abc28bcfde18cececc858efd4"
            )
            panel = report["panels"]["heldout"]
            self.assertEqual(
                panel["paired"],
                dict(zip(("both", "menu_only", "fields_only", "neither"), paired, strict=True)),
            )
            self.assertEqual(sum(panel["family_delta"].values()), paired[2] - paired[1])
            self.assertEqual(panel["methods"]["rule"]["counts"]["exact"], 33)
            self.assertEqual(panel["methods"]["menu"]["counts"]["tokens"], 34240)
            self.assertEqual(panel["methods"]["fields"]["counts"]["tokens"], 35616)

    def test_host_and_confirmation_accounting(self):
        for report in self.reports.values():
            for split, panel in report["panels"].items():
                for method, v in panel["methods"].items():
                    n = v["counts"]
                    conf = v["with_rule_confirmation"]
                    host = v["host"]
                    self.assertEqual(n["questions"], 48 if split == "heldout" else 16)
                    self.assertEqual(host["episodes"], n["questions"] * 72)
                    self.assertEqual(host["fields_outside_grant"], 0)
                    self.assertEqual(host["explicit_stale_reliance"], 0)
                    if method == "rule":
                        self.assertIsNone(conf)
                        continue
                    self.assertEqual(conf["mismatches"] + conf["matches"], n["questions"])
                    self.assertEqual(
                        conf["matches"],
                        conf["correct_action"] + conf["wrong_action"] + conf["shared_clarify"],
                    )
                    self.assertEqual(
                        n["correct_actions"],
                        conf["correct_action"] + conf["blocked_correct_action"],
                    )
                    self.assertLessEqual(conf["extra_fields"], host["extra_returned_fields"])

    def test_only_primary_heldout_inputs_in_offline_review(self):
        report = self.reports["1.7B"]
        html = review.render(self.archives["1.7B"])
        data = json.loads(payload(html))
        self.assertEqual(data["study"], report["study"])
        self.assertEqual(len(data["rows"]), 48)
        expected = [r for r in report["rows"] if r["split"] == "heldout"]
        for row, src in zip(data["rows"], expected, strict=True):
            self.assertEqual(
                row,
                {
                    k: src[k]
                    for k in ("key", "group", "text", "gold", "menu", "rule", "bits", "fields")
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

    def test_secondary_archive_is_not_a_primary_review(self):
        with self.assertRaisesRegex(ValueError, "primary checkpoint"):
            review.render(self.archives["0.6B"])

    def test_display_text_cannot_terminate_the_json_block(self):
        text = "Review the </script> example first"
        report = self.reports["1.7B"]
        row = next(r for r in report["rows"] if r["split"] == "heldout")
        with patch.dict(row, text=text), patch.object(review, "score", return_value=report):
            html = review.render(None)
        self.assertEqual(html.count("</script>"), 2)
        self.assertEqual(json.loads(payload(html))["rows"][0]["text"], text)
