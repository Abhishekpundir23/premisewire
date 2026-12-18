"""Verify the offline replay uses measured results while omitting real reference strings."""

import json
import re
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import review_refs_demo as demo
from experiments.review_refs import benchmark
from premisewire import canonical


def embedded(page):
    return page.split('id="data" type="application/json">', 1)[1].split("</script>", 1)[0]


class ReviewRefsDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = subprocess.check_output(
            [sys.executable, "-m", "examples.review_refs_demo"], timeout=45
        ).decode()

    def test_complete_replay_matches_an_independent_run(self):
        data = embedded(self.page)
        study = benchmark(details=True)
        self.assertEqual(data, canonical(study))
        self.assertNotRegex(data, r"r1\.[a-zA-Z0-9_-]{43}|[a-f0-9]{64}|desk\.db|pending\.json")
        shortcuts = re.findall(r'<button data-case="([a-z_]+)">', self.page)
        self.assertEqual(shortcuts, ["ready", "reordered", "revoke", "publish"])
        rows = {row["id"]: row for row in study["details"]}
        self.assertTrue(set(shortcuts).issubset(rows))
        self.assertEqual(set(study["methods"]), {"refs", "copy", "checked", "template"})
        ready = rows["ready"]["methods"]["refs"]
        self.assertEqual(ready["draft"], ["brief.status", "audit.receipt_current"])
        self.assertIs(ready["released"][1]["after"], False)
        for key in shortcuts[1:]:
            self.assertIsNone(rows[key]["methods"]["refs"]["released"])
            self.assertEqual(rows[key]["methods"]["copy"]["outcome"], "wrong")

    def test_only_the_fixed_inline_blocks_are_allowed(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        marker = "</script><script>__SCRIPT_HASH__"
        with patch.object(demo, "records", return_value={"message": marker}):
            rendered = demo.render()
        self.assertNotIn(marker, rendered)
        self.assertEqual(json.loads(embedded(rendered)), {"message": marker})

    def test_only_aliases_can_enter_the_reference_diagram(self):
        for token in ("r1." + "X" * 43, "brief.status/other", "brief.status\n"):
            case = {"methods": {"refs": {"draft": [token]}}}
            with (
                self.subTest(token=token),
                patch.object(demo, "benchmark", return_value={"details": [case]}),
                self.assertRaisesRegex(ValueError, "expected a reference alias"),
            ):
                demo.render()
