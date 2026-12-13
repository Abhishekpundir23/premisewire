"""Replay the offline tutorial using the installed package."""

import json
import unittest
from unittest.mock import patch

from examples import late_replies


class LateDemoTest(unittest.TestCase):
    def test_late_reply_changes_evidence_without_changing_the_step(self):
        newer, older, note, outage, recovered = late_replies.records()
        first, second = newer["check"], older["check"]
        self.assertEqual((first["request"], second["request"]), ("qa-30", "qa-29"))
        self.assertEqual(first["state"], "current")
        self.assertEqual(first["latest_snapshot"], second["latest_snapshot"])
        self.assertEqual(second["state"], "stale")
        self.assertTrue(second["same_action"])
        self.assertEqual(second["issued_action"], "refresh")
        self.assertEqual(second["origins"], ["build"])
        self.assertEqual(second["reviewed_status"], second["latest_status"])
        self.assertNotEqual(second["reviewed_receipt"], second["latest_receipt"])
        for event in (note, outage, recovered):
            self.assertEqual(event["reply"], newer["reply"])
        self.assertTrue(note["check"]["current"])
        self.assertFalse(note["check"]["same_snapshot"])
        self.assertEqual(outage["check"]["state"], "blocked")
        self.assertEqual(outage["check"]["missing"], ["build"])
        self.assertEqual(outage["check"]["required_action"], "request")
        self.assertIsNone(outage["check"]["latest_receipt"])
        self.assertEqual(recovered["check"], note["check"])

    def test_offline_payload_reproduces_the_checks(self):
        page = late_replies.render()
        payload = page.split('<script type="application/json" id="events">', 1)[1].split(
            "</script>", 1
        )[0]
        self.assertEqual(json.loads(payload), late_replies.records())
        self.assertIn("default-src 'none'", page)
        self.assertNotIn(" src=", page)
        self.assertNotIn("https:", page)
        self.assertNotIn("__EVENTS__", page)
        self.assertNotIn("Lab approved the device", page)
        with patch.object(late_replies, "records", return_value=["</script><b>data</b>"]):
            self.assertEqual(late_replies.render().count("</script>"), 2)
