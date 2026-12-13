"""Verify the acceptance timing replay and the separate historical archive."""

import json
import unittest
from unittest.mock import patch

from examples import acceptance_demo


class AcceptanceDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = acceptance_demo.records()
        cls.cases = cls.data["cases"]

    def test_update_at_each_boundary(self):
        self.assertEqual(self.data["reply"]["action"], "withdraw")
        self.assertEqual(len(self.cases), 9)
        updates = {"build": "stale", "guide": "current", "missing": "blocked"}
        for change, state in updates.items():
            for timing, boundary in (("before", 1), ("gap", 2), ("after", 3)):
                with self.subTest(change=change, timing=timing):
                    trial = self.cases[f"{change}-{timing}"]
                    for index, field in enumerate(("first", "second", "at_write", "now")):
                        check = trial[field]
                        self.assertEqual(check["same_snapshot"], index < boundary)
                        self.assertEqual(check["state"], "current" if index < boundary else state)
                    written = change == "guide" or timing != "before"
                    accepted = change == "guide" or timing == "after"
                    self.assertEqual(trial["written"], int(written))
                    decision = trial["decision"]
                    self.assertEqual(decision["outcome"], "recorded" if accepted else state)
                    self.assertEqual(decision["delivery"], trial["at_write"])
                    self.assertEqual(decision["revision"], 1 if timing == "after" else 2)
                    self.assertEqual(decision["acceptance"] is not None, accepted)
                    self.assertEqual(len(trial["outstanding"]["requests"]), int(accepted))
                    self.assertEqual(trial["archive"] is not None, accepted)
                    self.assertEqual("recovery" in trial, accepted)

    def test_only_the_second_read_path_commits_across_the_gap(self):
        for change, action in (("build", "refresh"), ("missing", "request")):
            trial = self.cases[f"{change}-gap"]
            self.assertTrue(trial["second"]["current"])
            self.assertEqual(trial["written"], 1)
            self.assertEqual(trial["at_write"]["required_action"], action)
            self.assertIsNone(trial["decision"]["completion"])
            self.assertIsNone(trial["archive"])

    def test_lost_confirmation_reuses_the_exact_historical_record(self):
        replays = [case for case in self.cases.values() if case["archive"]]
        self.assertEqual(len(replays), 5)
        for case in replays:
            accepted = case["decision"]["acceptance"]
            direct, retry = case["archive"], case["recovery"]
            self.assertEqual(accepted["snapshot"], case["at_write"]["latest_snapshot"])
            self.assertEqual(accepted["revision"], case["decision"]["revision"])
            self.assertEqual(direct["first"]["outcome"], "archived")
            self.assertEqual(retry["first"], direct["first"])
            self.assertEqual(retry["reopened"], case["outstanding"])
            self.assertEqual(retry["retry"]["outcome"], "duplicate")
            self.assertEqual(retry["retry"]["ack"], direct["first"]["ack"])
            for delivery in (direct, retry):
                self.assertEqual(delivery["saved"], accepted)
                self.assertEqual(delivery["confirmation"]["outcome"], "confirmed")
                self.assertEqual(delivery["remaining"]["requests"], [])
        later = self.cases["build-after"]
        self.assertNotEqual(later["now"]["latest_snapshot"], later["recovery"]["saved"]["snapshot"])
        self.assertFalse(later["now"]["current"])

    def test_replay_embeds_only_offline_results(self):
        page = acceptance_demo.render()
        payload = page.split('<script type="application/json" id="records">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(payload), self.data)
        self.assertIn("default-src 'none'", page)
        for value in (" src=", "https:", "__RECORDS__", "Lab approved the device", ".sqlite"):
            self.assertNotIn(value, page)
        with patch.object(acceptance_demo, "records", return_value=["</script><b>data</b>"]):
            self.assertEqual(acceptance_demo.render().count("</script>"), 2)
