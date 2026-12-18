"""Verify the paired replay against the synthetic source and its offline policy."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch

from examples import interval_demo as demo
from experiments.interval.score import score
from experiments.interval.study import PACKAGES, design


def embedded(page):
    raw = page.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(raw)


class IntervalDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = demo.cases()
        with patch.object(demo, "cases", return_value=cls.records):
            cls.page = demo.render()

    def test_only_held_out_authorized_pairs_and_no_simulated_predictions(self):
        data = embedded(self.page)
        self.assertEqual(data["scores"], {})
        self.assertEqual(data["count"], 72)
        self.assertEqual(len(data["pairs"]), 24)
        paired = []
        for case in self.records:
            if case.split != "test" or case.grant != "both":
                self.assertNotIn(case.feed["case"], self.page)
                self.assertNotIn(case.key, self.page)
                continue
            if case.scenario.startswith(("steady", "recovered")):
                paired.append(case)
        for cases, histories in zip(
            zip(paired[::2], paired[1::2], strict=True), data["pairs"], strict=True
        ):
            left, right = histories
            self.assertEqual(left["views"]["ends"], right["views"]["ends"])
            self.assertNotEqual(left["views"]["plain"], right["views"]["plain"])
            self.assertEqual([h["checked"]["continuous"] for h in histories], ["yes", "no"])
            for case, item in zip(cases, histories, strict=True):
                self.assertEqual(item["answers"], {})
                self.assertEqual(item["checked"], case.truth)
                for arm in demo.ARMS:
                    self.assertEqual(item["views"][arm], demo.evidence(case, arm))
                for sample, step in zip(case.feed["samples"], item["steps"], strict=True):
                    self.assertEqual(step["status"], sample["status"])
                    self.assertEqual(step["attempt"], sample["attempt"])
                    self.assertEqual(
                        step["failures"],
                        [
                            [name, job["conclusion"]]
                            for name, job in sample["jobs"].items()
                            if job["conclusion"] != "success"
                        ],
                    )

    def test_missing_or_invalid_detail_reports_are_refused(self):
        for reports in [({},), ({}, {}), ({}, {}, {})]:
            with self.subTest(count=len(reports)), self.assertRaises(ValueError):
                demo.render(reports)

    def test_scored_views_bind_both_models_and_exclude_archives(self):
        # Fixed letter choices exercise presentation plumbing without running inference.
        frozen = design()
        key, records, _, prompts = frozen
        first = next(c for c in records if c.block == 1 and c.scenario == "steady1")
        with (
            patch("experiments.interval.score.design", return_value=frozen),
            patch.object(demo, "cases", return_value=records),
        ):
            reports = []
            for model, logits in zip(demo.MODELS.values(), ([1, 0, 0], [0, 1, 0]), strict=True):
                archive = dict(
                    study=key,
                    model=model,
                    packages=PACKAGES,
                    predictions=[[p, logits, 5, 7] for p in prompts],
                )
                reports.append(score(archive, details=True))
            page = demo.render(reports[::-1])
            data = embedded(page)
            self.assertNotIn("predictions", page)
            self.assertNotIn("archive", json.dumps(data))
            for report in reports:
                model = report["model"]
                self.assertEqual(
                    data["pairs"][0][0]["answers"][model], report["answers"][first.key]
                )
                for field in ("summary", "pairs", "paired"):
                    self.assertEqual(data["scores"][model][field], report[field]["test"])
            with self.assertRaises(ValueError):
                demo.render([reports[0], reports[0]])
            reports[1]["pairs"]["test"]["events"] += 1
            with self.assertRaises(ValueError):
                demo.render(reports)

    def test_checked_answer_must_agree_with_independent_jobs(self):
        records = deepcopy(self.records)
        sample = next(case for case in records if case.split == "test")
        sample.truth["continuous"] = "unknown"
        with (
            patch.object(demo, "cases", return_value=records),
            self.assertRaisesRegex(ValueError, "source jobs"),
        ):
            demo.render()

    def test_text_cannot_change_the_script_style_or_policy(self):
        marker = "</script><script>__STYLE_HASH__ __STUDY__</script>"
        with (
            patch.object(demo, "cases", return_value=self.records),
            patch.object(demo, "evidence", return_value=marker),
        ):
            page = demo.render()
        self.assertNotIn(marker, page)
        self.assertEqual(embedded(page)["pairs"][0][0]["views"]["plain"], marker)
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(block.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
