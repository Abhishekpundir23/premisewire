"""The offline page must show a complete measured history and keep the study inert."""

import json
import unittest
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from unittest.mock import patch

from examples import renewal_demo as demo


def embedded(page):
    raw = page.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(raw)


class RenewalDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo.benchmark(details=True)

    def test_every_trial_and_intermediate_observation_survives_without_reexecution(self):
        with patch.object(demo, "benchmark", side_effect=AssertionError("unexpected replay")):
            study = embedded(demo.render(self.data))
        for key in ("methods", "details"):
            self.assertEqual(study[key], self.data[key])
        self.assertNotIn("fields", study)
        ids, titles = zip(*study["scenarios"], strict=True)
        self.assertCountEqual(ids, self.data["details"])
        self.assertEqual(len(set(titles)), self.data["cases"])
        self.assertEqual(ids[0], "recovered")
        recovered = study["details"][ids[0]]
        self.assertEqual(
            [event["status"] for event in recovered["timeline"]],
            ["supported", "refuted", "supported"],
        )
        self.assertEqual(recovered["methods"]["patch"]["outcome"], "renewed")
        self.assertEqual(recovered["methods"]["endpoint"]["outcome"], "stale")

    def test_partial_study_and_gap_in_recovered_history_are_refused(self):
        for path in [
            ("details",),
            ("details", "restored"),
            ("details", "recovered", "timeline", 1),
            ("details", "failed", "methods", "endpoint"),
            ("details", "proof", "methods", "patch", "bytes"),
            ("methods", "full", "stale"),
            ("methods", "delta"),
        ]:
            with self.subTest(path=path):
                data = deepcopy(self.data)
                target = data
                for key in path[:-1]:
                    target = target[key]
                del target[path[-1]]
                with self.assertRaisesRegex(ValueError, "details=True"):
                    demo.render(data)

    def test_study_text_cannot_change_the_offline_script_or_its_policy(self):
        marker = "</script><script>__STYLE_HASH__ __STUDY__</script>"
        data = deepcopy(self.data)
        data["details"]["recovered"]["reason"] = marker
        page = demo.render(data)
        self.assertNotIn(marker, page)
        self.assertEqual(embedded(page)["details"], data["details"])
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(block.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
