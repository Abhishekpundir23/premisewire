"""The offline replay must preserve all four trials for every recorded schedule."""

import json
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import recipient_demo as demo
from experiments.recipients import _ENCODINGS, _KEY, _RECEIVERS


def embedded(page):
    raw = page.split('<script id="study" type="application/json">', 1)[1].split("</script>", 1)[0]
    return json.loads(raw)


class RecipientDemo(unittest.TestCase):
    def setUp(self):
        # Distinguishable rows catch accidental substitution between desks and
        # formats. This page test needs no subprocess or local Node installation.
        def panel(case):
            return {
                kind: {desk: {"trial": [case, kind, desk]} for desk in _RECEIVERS}
                for kind in _ENCODINGS
            }

        self.data = dict(
            cases=len(_KEY),
            methods=panel("totals"),
            details={case: panel(case) for case in _KEY},
            fields=["unused report contents"],
        )

    def test_every_schedule_keeps_its_own_results_without_a_new_trial(self):
        with patch.object(demo, "benchmark", side_effect=AssertionError("unexpected replay")):
            page = demo.render(self.data)
        study = embedded(page)
        self.assertEqual(study["methods"], self.data["methods"])
        self.assertEqual(study["details"], self.data["details"])
        self.assertNotIn(self.data["fields"][0], page)
        scenarios = study["scenarios"]
        self.assertCountEqual([key for key, *_ in scenarios], _KEY)
        self.assertEqual(len({title for _, title, _ in scenarios}), len(_KEY))
        self.assertTrue(all(title and story for _, title, story in scenarios))

    def test_summary_or_partial_comparison_cannot_be_presented_as_a_full_study(self):
        for path in [
            ("details",),
            ("details", "late"),
            ("details", "wrong_task", "json"),
            ("details", "during_read", "a2a", "node"),
            ("methods", "json", "python"),
        ]:
            with self.subTest(path=path):
                parent = self.data
                for key in path[:-1]:
                    parent = parent[key]
                with patch.dict(parent):
                    del parent[path[-1]]
                    with self.assertRaisesRegex(ValueError, "details=True"):
                        demo.render(self.data)

    def test_only_fixed_code_is_allowed_and_study_stays_inert(self):
        marker = "</script><script>__STYLE_HASH__ __STUDY__</script>"
        self.data["details"]["control"]["json"]["python"]["note"] = marker
        page = demo.render(self.data)
        self.assertNotIn(marker, page)
        self.assertEqual(embedded(page)["details"], self.data["details"])
        self.assertIn("default-src 'none'", page)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(block.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
