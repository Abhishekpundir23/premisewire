"""Reconcile the offline review queue with the complete labelled simulation."""

import json
import unittest
from base64 import b64encode
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import ledger_demo as demo


def embedded(page):
    tag = '<script type="application/json" id="demo">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class LedgerDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.study = cls.data["study"]
        cls.histories = {row["key"]: row["steps"] for row in cls.study["rows"]}

    def test_cli_embeds_the_complete_study(self):
        with (
            patch.object(demo, "study", return_value=self.study) as study,
            redirect_stdout(StringIO()) as out,
        ):
            demo.main()
        study.assert_called_once_with(details=True)
        self.assertEqual(out.getvalue(), self.page + "\n")
        self.assertEqual(self.data["notes"], demo.NOTES)
        self.assertEqual(len(self.histories), self.study["histories"])
        self.assertEqual(len(self.histories), 72)

    def test_opening_view_exposes_a_reversal(self):
        steps = self.histories["b1-recovered1"]
        note = next(n for n in self.data["notes"] if n["id"] == "recovery")
        self.assertIn("release.approved", note["goals"])
        self.assertEqual(
            [s["answers"]["release.approved"] for s in steps[:4]],
            ["supported", "conflict", "conflict", "supported"],
        )
        for goal in note["goals"]:
            self.assertEqual(steps[0]["answers"][goal], steps[3]["answers"][goal])
        self.assertIn("recovery", steps[3]["pending"])
        self.assertNotIn("recovery", steps[3]["baseline"])

    def test_counts_use_each_snapshot_before_its_acknowledgments(self):
        checks = required = 0
        misses = Counter()
        extras = Counter()
        for steps in self.histories.values():
            self.assertEqual([s["epoch"] for s in steps], [1, 2, 3, 4, 5])
            self.assertEqual([s["version"] for s in steps], ["v1", "v1", "v2", "v3", "v1"])
            for note in self.data["notes"]:
                key = note["id"]
                reviewed = previous = steps[0]["answers"]
                pending = False
                self.assertNotIn(key, steps[0]["pending"])
                for step in steps[1:]:
                    current = step["answers"]
                    changed = any(previous[g] != current[g] for g in note["goals"])
                    differs = any(reviewed[g] != current[g] for g in note["goals"])
                    pending |= changed
                    self.assertEqual(changed, key in step["adjacent"])
                    self.assertEqual(differs, key in step["baseline"])
                    self.assertEqual(pending, key in step["pending"])
                    checks += 1
                    required += pending
                    for method in ("ledger", "replay", "baseline", "adjacent"):
                        flagged = key in step["pending" if method == "ledger" else method]
                        misses[method] += pending and not flagged
                        extras[method] += flagged and not pending
                    if key in step["acknowledged"]:
                        self.assertTrue(pending)
                        reviewed = current
                        pending = False
                    previous = current
        self.assertEqual(checks, self.study["notes"])
        self.assertEqual(required, self.study["required"])
        for method, missed in misses.items():
            report = self.study["methods"][method]
            self.assertEqual(missed, report["missed"])
            self.assertEqual(extras[method], report["unnecessary"])

    def test_delayed_review_retries_and_access_checks_are_represented(self):
        steps = self.histories["b1-recovered1"]
        events = {
            (s["epoch"], event["event"], event["outcome"]) for s in steps for event in s["controls"]
        }
        self.assertTrue(
            {
                (3, "late_ack", "rejected"),
                (3, "retry_ack", "duplicate"),
                (4, "retry_update", "duplicate"),
                (5, "withdraw", "deny"),
            }.issubset(events)
        )
        self.assertIn("citation", steps[2]["pending"])
        self.assertEqual(steps[2]["acknowledged"], ["citation"])
        self.assertNotIn("citation", steps[3]["pending"])

    def test_offline_page_escapes_input_and_pins_code(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        self.assertNotRegex(self.page, r'"(?:ticket|receipt|stamp|samples|jobs|timing_ns)"\s*:')
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        attack = "</script><script>oops()</script>"
        with patch.object(demo, "study", return_value={"text": attack}):
            page = demo.render()
        self.assertNotIn(attack, page)
        self.assertEqual(embedded(page)["study"]["text"], attack)
