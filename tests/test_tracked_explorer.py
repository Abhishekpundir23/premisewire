"""The local explorer replays exactly the benchmark, including its blind spots."""

import json
import re
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from experiments.tracked import benchmark, explorer


def payload(html):
    return json.loads(
        html.split('<script id="study" type="application/json">')[1].split("</script>")[0]
    )


class TrackedExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = explorer.render()

    def test_command_embeds_all_schedules_and_methods(self):
        data = payload(self.html)
        self.assertEqual(data, benchmark(details=True))
        scenes = self.html.split("const scenes = {")[1].split("};")[0]
        keys = re.findall(r"^  (\w+): \[", scenes, flags=re.MULTILINE)
        self.assertEqual(keys[0], "before_commit")
        self.assertCountEqual(keys, data["details"])
        self.assertEqual(len(keys), 18)
        misses = [
            key
            for key, scene in data["details"].items()
            if scene["source"] == "c" and all(m["answer"] for m in scene["methods"].values())
        ]
        self.assertCountEqual(misses, re.findall(r'<button data-case="(\w+)"', self.html))
        cli = subprocess.check_output(
            [sys.executable, "-m", "experiments.tracked.explorer"], text=True, timeout=20
        )
        self.assertEqual(cli, self.html)

    def test_inline_integrity_and_inert_json(self):
        for marker in ("__DATA__", " src=", "https:", ".innerHTML", "fetch(", "localStorage"):
            self.assertNotIn(marker, self.html)
        self.assertIn("default-src 'none'", self.html)
        for tag in ("style", "script"):
            body = self.html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.html)
        probe = {"example": "</script><p>text</p>"}
        with patch.object(explorer, "benchmark", return_value=probe):
            isolated = explorer.render()
        self.assertEqual(payload(isolated), probe)
        self.assertNotIn(probe["example"], isolated)
