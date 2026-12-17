"""Offline release review decisions across all simulated host choices."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from itertools import product

from examples import recheck_demo


class RecheckDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes = recheck_demo.records()

    def test_timeline_marks_the_note_and_excludes_captures(self):
        for key, scene in self.scenes.items():
            with self.subTest(key=key):
                self.assertEqual(set(scene), {"title", "story", "steps", "opening", "outcomes"})
                self.assertEqual(scene["opening"], 2 if key == "later" else 1)
                self.assertEqual(len(scene["steps"]), 2 if key in ("optional", "outage") else 3)
        self.assertEqual(self.scenes["later"]["steps"], self.scenes["restored"]["steps"])
        raw = json.dumps(self.scenes)
        self.assertNotRegex(raw, r"[0-9a-f]{40}")
        for text in ("fingerprint", "digest", "run_id", "example/paintbox", "supported", "refuted"):
            self.assertNotIn(text, raw)

    def test_all_choices_only_return_permitted_guidance(self):
        stable = dict(action="retain", reason="unchanged", changed=[])
        verdict = dict(action="ask", reason="changed", changed=["status"])
        receipt = dict(action="ask", reason="changed", changed=["receipt_current"])
        both = dict(action="ask", reason="changed", changed=["receipt_current", "status"])
        scopes = ("status", "receipt", "both")
        allowed = {
            "rerun": (stable, receipt, receipt),
            "optional": (stable, stable, stable),
            "restored": (verdict, receipt, both),
            "later": (verdict, stable, verdict),
            "outage": (dict(action="wait", reason="unavailable", changed=[]),) * 3,
            "recovery": (dict(action="ask", reason="interrupted", changed=[]),) * 3,
        }
        self.assertEqual(set(self.scenes), set(allowed))
        for key, answers in allowed.items():
            outcomes = self.scenes[key]["outcomes"]
            self.assertEqual(len(outcomes), 48)
            for select, grant, confirm in product(scopes, (*scopes, "none"), (*scopes, "missing")):
                choice = f"{select}/{grant}/{confirm}"
                with self.subTest(key=key, choice=choice):
                    if grant not in (select, "both"):
                        expected = dict(action="deny", reason="denied", changed=[])
                    elif confirm == "missing":
                        expected = dict(action="ask", reason="unconfirmed", changed=[])
                    elif confirm != select:
                        expected = dict(action="ask", reason="mismatch", changed=[])
                    else:
                        expected = answers[scopes.index(select)]
                    self.assertEqual(outcomes[choice], expected)

    def test_standalone_page_replays_decisions_with_pinned_script_and_style(self):
        page = subprocess.check_output(
            [sys.executable, "-m", "examples.recheck_demo"], timeout=20
        ).decode()
        self.assertEqual(page, recheck_demo.render())
        raw = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(raw), self.scenes)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotRegex(page, r"https?://")
