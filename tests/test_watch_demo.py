"""Check the demo against full replay of all three order histories."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import watch_demo as demo
from premisewire import Journal, parse, receipt, trace_visibility


def embedded(page):
    start = '<script type="application/json" id="data">'
    return json.loads(page.split(start, 1)[1].split("</script>", 1)[0])


class WatchDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.policy, cls.events = parse(cls.data["source"])
        cls.reports = cls.data["reports"]

    def test_recount_replaces_evidence_for_only_two_decisions(self):
        self.assertEqual(self.data["source"], demo.ORDER.read_text(encoding="utf-8"))
        self.assertEqual(self.data["messages"], {e.id: e.evidence for e in self.events})
        self.assertEqual(
            [(e.id, e.kind, e.value) for e in self.events[2:]],
            [
                ("depot:1", "assert", "reserved"),
                ("depot:2", "retract", "depot:1"),
                ("depot:3", "assert", "reserved"),
            ],
        )
        for goal in ("packing.ready", "dispatch.ready", "receipt.ready"):
            with self.subTest(goal=goal):
                before = self.data["before"][goal]
                after = self.data["after"][goal]
                self.assertEqual(before, receipt(self.policy, self.events[:3], goal))
                self.assertEqual(after, receipt(self.policy, self.events, goal))
                self.assertEqual((before["status"], after["status"]), ("supported", "supported"))
                if goal == "receipt.ready":
                    self.assertEqual(before, after)
                    self.assertEqual(set(after["facts"]), {"till:1"})
                else:
                    old, new = before["facts"].keys(), after["facts"].keys()
                    self.assertEqual(new - old, {"depot:3"})
                    self.assertEqual(old - new, {"depot:1"})
                    kept = {"till:1"} if goal == "packing.ready" else {"till:1", "courier:1"}
                    self.assertEqual(old & new, kept)

    def test_every_step_and_finding_matches_full_visibility(self):
        opening = [dict(kind="commit", events=["till:1", "courier:1", "depot:1"])]
        start = Journal(self.policy, "orders", self.events[:3], boundaries=opening)
        self.assertEqual(set(self.reports), {"separate", "together", "gap"})
        self.assertEqual(len({report["target"] for report in self.reports.values()}), 3)
        for mode, report in self.reports.items():
            suffix = [
                dict(kind="gap" if mode == "gap" else "commit", events=["depot:2", "depot:3"])
            ]
            if mode == "separate":
                suffix = [dict(kind="commit", events=[key]) for key in ("depot:2", "depot:3")]
            end = Journal(self.policy, "orders", self.events, boundaries=opening + suffix)
            self.assertEqual((report["since"], report["target"]), (start.pin, end.pin))
            self.assertEqual(report["events"], 2)
            self.assertEqual(report["complete"], mode != "gap")
            self.assertEqual(set(report["answers"]), set(demo.GOALS))
            expected = [dict(**step, changes={}) for step in suffix]
            for goal, answer in report["answers"].items():
                with self.subTest(mode=mode, goal=goal):
                    replay = trace_visibility(
                        (self.policy, self.events[:3]),
                        (self.policy, self.events),
                        goal,
                        boundaries=suffix,
                    )
                    keys = ("before", "after", "evidence_changed", "findings")
                    self.assertEqual(answer, {k: replay[k] for k in keys})
                    for point, step in zip(expected, replay["steps"], strict=True):
                        if step["change"] != "none":
                            point["changes"][goal] = {k: step[k] for k in ("status", "change")}
            self.assertEqual(report["steps"], expected)

    def test_dashboard_distinguishes_gap_from_one_save(self):
        for mode, report in self.reports.items():
            with self.subTest(mode=mode):
                separate = mode == "separate"
                self.assertEqual(report["work"], dict(rules=4 if separate else 0, hashed=1))
                for goal, answer in report["answers"].items():
                    depends = goal != "receipt.ready"
                    self.assertEqual(answer["evidence_changed"], depends)
                    returned = "yes" if separate and depends else "no"
                    self.assertEqual(
                        answer["findings"]["returned"], "unknown" if mode == "gap" else returned
                    )
                    if separate and depends:
                        first = report["steps"][0]["changes"][goal]
                        self.assertEqual(first, dict(change="verdict", status="unknown"))
                    if mode == "together" and depends:
                        only = report["steps"][0]["changes"][goal]
                        self.assertEqual(only, dict(change="evidence", status="supported"))

    def test_offline_page_uses_only_fixed_script_and_style(self):
        with redirect_stdout(StringIO()) as out:
            demo.main()
        self.assertEqual(out.getvalue(), self.page + "\n")
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            checksum = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)
        for name, choices in (("mode", self.reports), ("goal", demo.GOALS)):
            for choice in choices:
                self.assertIn(f'name="{name}" type="radio" value="{choice}"', self.page)
        injected = "</script><script>alert(1)</script>"
        payload = dict(self.data, source=injected)
        with patch.object(demo, "_replay", return_value=payload):
            page = demo.render()
        self.assertNotIn(injected, page)
        self.assertEqual(embedded(page), payload)
