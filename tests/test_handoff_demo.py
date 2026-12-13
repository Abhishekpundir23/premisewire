"""Check each interrupted handoff against its expected arrivals and retained records."""

import json
import unittest
from unittest.mock import patch

from examples import handoff_demo


class HandoffDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = handoff_demo.records()
        cls.cases = cls.data["cases"]

    def test_arrivals_and_reconciliation(self):
        expected = {
            "before-none-seen": (None, "recorded"),
            "before-outage-seen": (None, None),
            "before-outage-delayed": (None, None),
            "before-flight-seen": (None, "stale"),
            "before-flight-delayed": (None, "recorded"),
            "after-none-seen": ("recorded", "duplicate"),
            "after-outage-seen": ("recorded", None),
            "after-outage-delayed": ("recorded", None),
            "after-flight-seen": ("stale", None),
            "after-flight-delayed": ("recorded", None),
        }
        self.assertEqual(self.cases.keys(), expected.keys())
        for key, pair in expected.items():
            with self.subTest(key=key):
                queued, interrupted, reopened, recovery, final = self.cases[key]
                self.assertEqual(queued["event"]["delivery"]["outcome"], "recorded")
                self.assertEqual(interrupted["recipient"], reopened["recipient"])
                self.assertEqual(recovery["recipient"], final["recipient"])
                for step in self.cases[key][:-1]:
                    (item,) = step["outbox"]["requests"]
                    self.assertEqual(item["request"], "review-1")
                    self.assertEqual(item["destination"], "desk")
                for step, outcome in zip((interrupted, recovery), pair, strict=True):
                    arrival = step["event"].get("arrival")
                    if outcome is None:
                        self.assertIsNone(arrival)
                    else:
                        self.assertEqual(arrival["outcome"], outcome)
                        self.assertEqual(
                            arrival["delivery"], self.data["checks"][step["desk"]["snapshot"]]
                        )
                if pair[1] is None:
                    self.assertIsNone(recovery["event"]["prepared"]["notice"])
                    prior = interrupted["event"].get("arrival", {}).get("ack")
                    self.assertEqual(recovery["event"]["lookup"], prior)
                if "recorded" in pair:
                    self.assertEqual(final["outbox"]["requests"], [])
                    self.assertEqual(final["event"]["acknowledgement"]["outcome"], "acknowledged")
                    saved = interrupted if pair[0] == "recorded" else recovery
                    self.assertEqual(final["recipient"]["completion"]["revision"], 1)
                    self.assertEqual(final["recipient"], saved["recipient"])
                else:
                    self.assertEqual(final["outbox"], queued["outbox"])
                    self.assertIsNone(final["event"]["acknowledgement"])
                    self.assertIsNone(final["recipient"]["completion"])

    def test_timing_and_local_evidence(self):
        self.assertEqual(self.data["reply"]["action"], "withdraw")
        for key, steps in self.cases.items():
            interruption, update, visibility = key.split("-")
            change_at = {"none": 5, "flight": 1 if interruption == "after" else 3, "outage": 2}
            for i, step in enumerate(steps):
                with self.subTest(key=key, step=i):
                    for role in ("sender", "desk"):
                        updated = i >= change_at[update] and (
                            role == "sender" or visibility == "seen"
                        )
                        check = self.data["checks"][step[role]["snapshot"]]
                        self.assertEqual(check["current"], not updated)
                        self.assertEqual(
                            check["required_action"], "refresh" if updated else "withdraw"
                        )
                    if "arrival" in step["event"]:
                        prepared = step["event"]["prepared"]
                        self.assertTrue(prepared["delivery"]["current"])
                        self.assertEqual(prepared["notice"]["destination"], "desk")

    def test_embedded_results_are_offline_and_escaped(self):
        page = handoff_demo.render()
        payload = page.split('<script type="application/json" id="records">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(payload), self.data)
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__RECORDS__", "Lab approved the device", ".sqlite"):
            self.assertNotIn(value, page)
        with patch.object(handoff_demo, "records", return_value=["</script><b>data</b>"]):
            self.assertEqual(handoff_demo.render().count("</script>"), 2)
