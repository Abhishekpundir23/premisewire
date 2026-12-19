"""Check each displayed meeting decision against its saved evidence."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import visibility_demo as demo
from premisewire import digest, parse, receipt, verify_visibility


def embedded(page):
    start = '<script type="application/json" id="data">'
    return json.loads(page.split(start, 1)[1].split("</script>", 1)[0])


class VisibilityDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.reports = cls.data["reports"]
        cls.before, cls.after = (
            parse((demo.FIXTURES / name).read_text(encoding="utf-8"))
            for name in ("before.pw", "after.pw")
        )

    def test_meeting_reuses_the_same_evidence_in_all_three_modes(self):
        with redirect_stdout(StringIO()) as out:
            demo.main()
        self.assertEqual(out.getvalue(), self.page + "\n")
        original = demo.FIXTURES.parent / "changes" / "after.pw"
        self.assertEqual(self.after, parse(original.read_text(encoding="utf-8")))
        policy, events = self.after
        self.assertEqual(self.before, (policy, events[:3]))
        self.assertEqual(self.data["messages"], {e.id: e.evidence for e in events[3:]})
        self.assertEqual([e.id for e in events[3:]], ["venue:2", "venue:3"])
        self.assertEqual((events[-1].kind, events[-1].value), ("retract", "venue:2"))
        self.assertEqual(receipt(*self.before, demo.GOAL), receipt(*self.after, demo.GOAL))
        self.assertNotEqual(digest(*self.before), digest(*self.after))

    def test_visible_decisions_and_hypothetical_interiors(self):
        policy, events = self.after
        self.assertEqual(set(self.reports), {"separate", "together", "gap"})
        for mode, report in self.reports.items():
            with self.subTest(mode=mode):
                groups = json.loads((demo.FIXTURES / f"{mode}.json").read_bytes())
                checked = verify_visibility(
                    self.before, self.after, demo.GOAL, report, boundaries=groups
                )
                self.assertEqual(checked, report)
                self.assertEqual(checked["before_snapshot"], digest(*self.before))
                self.assertEqual(checked["after_snapshot"], digest(*self.after))
                self.assertEqual(checked["before"], "supported")
                self.assertEqual(checked["after"], "supported")
                self.assertFalse(checked["evidence_changed"])
                end = len(self.before[1])
                for group, step in zip(groups, checked["steps"], strict=True):
                    start = end
                    end += len(group["events"])
                    self.assertEqual(step["kind"], group["kind"])
                    self.assertEqual(step["events"], [e.id for e in events[start:end]])
                    self.assertEqual(step["snapshot"], digest(policy, events[:end]))
                    actual = receipt(policy, events[:end], demo.GOAL)
                    self.assertEqual(step["status"], actual["status"])
                    interior = {
                        receipt(policy, events[:i], demo.GOAL)["status"]
                        for i in range(start + 1, end)
                    }
                    self.assertEqual(step["interior"], sorted(interior))
                self.assertEqual(end, len(events))

    def test_gap_preserves_uncertainty_about_the_hidden_interval(self):
        separate = self.reports["separate"]
        together = self.reports["together"]
        gap = self.reports["gap"]
        self.assertEqual([s["status"] for s in separate["steps"]], ["conflict", "supported"])
        self.assertEqual([s["change"] for s in separate["steps"]], ["verdict", "verdict"])
        self.assertTrue(separate["complete"])
        self.assertTrue(together["complete"])
        self.assertFalse(gap["complete"])
        for report in (gap, together):
            (step,) = report["steps"]
            self.assertEqual(step["change"], "none")
            self.assertEqual(step["interior"], ["conflict"])
        self.assertEqual(
            separate["findings"],
            dict(changed="yes", returned="yes", conflict="yes", evidence_only="no"),
        )
        self.assertEqual(together["findings"], dict.fromkeys(separate["findings"], "no"))
        self.assertEqual(gap["findings"], dict.fromkeys(separate["findings"], "unknown"))

    def test_offline_page_embeds_inert_data_and_pins_executable_blocks(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            checksum = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)
        for mode in self.reports:
            self.assertIn(f'name="mode" type="radio" value="{mode}"', self.page)
        malicious = "</script><script>alert(1)</script>"
        payload = dict(self.data, messages={"venue:2": malicious})
        with patch.object(demo, "_replay", return_value=payload):
            page = demo.render()
        self.assertNotIn(malicious, page)
        self.assertEqual(embedded(page), payload)
