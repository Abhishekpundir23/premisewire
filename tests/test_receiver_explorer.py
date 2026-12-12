"""Exercise the offline report with synthetic scores and real study prompts."""

import json
import unittest
from unittest.mock import patch

from experiments.receiver import explorer
from experiments.receiver.study import MODELS, PACKAGES, fingerprint, questions, schedule


class ReceiverExplorerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qs = questions()
        cls.tasks = schedule(cls.qs)

    @classmethod
    def fixture(cls, size):
        # Force ties on one checkpoint and a constant first letter on the other.
        scores = [int(size == "1.7B"), 0, 0, 0, 0, 0]
        return {
            "study": fingerprint(),
            "model": MODELS[size],
            "packages": PACKAGES,
            "host_us": {q.key: dict.fromkeys(q.host_us, 0) for q in cls.qs},
            "predictions": [[t.key, scores, 100, 50] for t in cls.tasks],
        }

    def test_embedded_data_replays_both_checkpoints_and_all_prompts(self):
        with patch.object(explorer, "_read", side_effect=self.fixture):
            page = explorer.render()
        self.assertNotIn("__STUDY_DATA__", page)
        self.assertNotIn("<script src", page)
        payload = page.split('<script id="data" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertNotIn("<", payload)
        report = json.loads(payload)
        cases = {row["id"]: row for row in report["cases"]}
        self.assertEqual(len(cases), 60)
        for task in self.tasks:
            q = cases[task.case]
            self.assertEqual(
                report["prefixes"][q["target"]]
                + q["records"][task.arm]
                + report["menus"][task.rotation],
                task.text,
            )
            self.assertEqual(q["followup"], q["expected"])
            self.assertEqual(q["conventional"], q["expected"])
        small, large = (report["runs"][size] for size in ("0.6B", "1.7B"))
        for key in cases:
            for arm in report["arms"]:
                self.assertEqual(small["cases"][key][arm]["letters"], "------")
                row = large["cases"][key][arm]
                self.assertEqual(row["letters"], "AAAAAA")
                self.assertEqual(row["balanced"], "abstain")
        self.assertEqual(small["arms"]["trace"]["pooled"]["abstain"], 360)
        self.assertEqual(large["arms"]["trace"]["pooled"]["correct"], 60)

    def test_inconsistent_archives_are_rejected(self):
        with (
            patch.object(
                explorer,
                "_read",
                side_effect=lambda size: self.fixture("1.7B" if size == "0.6B" else "0.6B"),
            ),
            self.assertRaisesRegex(ValueError, "model differs"),
        ):
            explorer.records()
        with (
            patch.object(
                explorer, "_read", side_effect=lambda size: self.fixture(size) | {"predictions": []}
            ),
            self.assertRaisesRegex(ValueError, "predictions"),
        ):
            explorer.records()

    def test_html_delimiters_stay_in_the_data(self):
        value = {"input": "</script><b>record</b>"}
        with patch.object(explorer, "records", return_value=value):
            page = explorer.render()
        self.assertNotIn(value["input"], page)
        self.assertEqual(page.count("</script>"), 2)
