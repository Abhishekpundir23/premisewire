"""The release walkthrough is a deterministic replay of a real observer and two workers."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256

from examples import observer_demo


class ObserverDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = observer_demo.records()
        cls.steps = report["steps"]
        cls.source = report["source"]

    def test_delivery_order_and_views(self):
        newest = 0
        outcomes = []
        for event in self.steps:
            received = event["received"]
            newest = max(newest, received)
            self.assertEqual(event["arrival"]["revision"], received)
            self.assertEqual(event["checked"]["revision"], newest)
            outcomes.append(event["outcome"])
        self.assertEqual(
            outcomes,
            [
                "advanced",
                "advanced",
                "delayed",
                "duplicate",
                "advanced",
                "advanced",
                "delayed",
                "advanced",
                "delayed",
            ],
        )

    def test_refresh_cost_and_confirmed_answers(self):
        for method in ("arrival", "checked"):
            prior = None
            for step in self.steps:
                result = step[method]["pending"]
                current = step[method]["revision"]
                if prior is None or self.source[prior - 1]["attempt"] is None:
                    self.assertIsNone(result)
                elif prior != current:
                    code = (
                        "unavailable"
                        if self.source[current - 1]["attempt"] is None
                        else "superseded"
                    )
                    self.assertEqual(result, dict(outcome=code, answer=None))
                else:
                    self.assertEqual(result["outcome"], "answered")
                    self.assertEqual(result["answer"], self.source[current - 1]["view"])
                prior = current
        failure = dict(status="refuted", receipt_current=False)
        self.assertEqual(self.steps[2]["checked"]["pending"]["answer"], failure)
        self.assertEqual(self.steps[2]["arrival"]["pending"]["outcome"], "superseded")
        recovered = self.steps[-1]["checked"]["pending"]
        self.assertEqual(recovered["answer"], dict(status="supported", receipt_current=False))

    def test_missing_delivery_and_outage_recovery(self):
        self.assertEqual([step["received"] for step in self.steps], [1, 2, 1, 2, 4, 5, 4, 6, 5])
        self.assertEqual([s["attempt"] for s in self.source], [1, 2, None, 3, None, 3])
        self.assertEqual(self.source[0]["view"], dict(status="supported", receipt_current=True))
        self.assertIsNone(self.source[4]["view"])
        self.assertEqual(self.source[3]["fingerprint"], self.source[5]["fingerprint"])
        self.assertNotEqual(self.source[3]["digest"], self.source[5]["digest"])

    def test_standalone_page_matches_replay_and_inline_hashes(self):
        rendered = subprocess.check_output(
            [sys.executable, "-m", "examples.observer_demo"], timeout=20
        ).decode()
        self.assertEqual(rendered, observer_demo.render())
        raw = rendered.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(raw), dict(source=self.source, steps=self.steps))
        self.assertIn("default-src 'none'", rendered)
        for tag in ("style", "script"):
            body = rendered.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", rendered)
        self.assertNotIn("innerHTML", rendered)
        self.assertNotIn("https://", rendered)
