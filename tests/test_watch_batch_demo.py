"""Check the ferry board against both methods and a full receipt and visibility replay."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import watch_batch_demo as demo
from premisewire import Journal, Watch, parse, receipt, trace_visibility


def embedded(page):
    tag = '<script type="application/json" id="data">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class FerryDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)

    def test_automatic_plan_follows_reach_and_group_count(self):
        self.assertEqual(set(self.data["routes"]), set(demo.GOALS))
        self.assertEqual(len(demo.GOALS), 4)
        for scope in ("channel", "berths"):
            item = self.data[scope]
            self.assertEqual(len(item["notices"]), 8)
            self.assertEqual(set(item["histories"]), {"singles", "pairs", "gaps"})
            for mode, row in item["histories"].items():
                with self.subTest(scope=scope, mode=mode):
                    separate = mode == "singles"
                    saves = 8 if separate else 4
                    potential = saves * (12 if scope == "channel" else 3)
                    strategy = "batch" if separate and scope == "channel" else "incremental"
                    self.assertEqual(
                        row["plan"],
                        dict(strategy=strategy, publications=saves, rules=12, potential=potential),
                    )
                    report = row["report"]
                    self.assertEqual(report["events"], 8)
                    self.assertEqual(
                        report["work"], dict(hashed=4, rules=potential if separate else 0)
                    )
                    self.assertEqual(report["complete"], mode != "gaps")
                    self.assertEqual(len(report["steps"]), saves)
                    self.assertEqual(set(report["answers"]), set(demo.GOALS))
                    for i, goal in enumerate(demo.GOALS):
                        answer = report["answers"][goal]
                        self.assertEqual(
                            (answer["before"], answer["after"]), ("supported", "supported")
                        )
                        self.assertTrue(answer["evidence_changed"])
                        self.assertEqual(
                            answer["findings"]["returned"],
                            {"singles": "yes", "pairs": "no", "gaps": "unknown"}[mode],
                        )
                        holds = [
                            k
                            for k, step in enumerate(report["steps"])
                            if goal in step["changes"]
                            and step["changes"][goal]["status"] == "unknown"
                        ]
                        expected = [0, 2, 4, 6] if scope == "channel" else [i * 2]
                        self.assertEqual(holds, expected if separate else [])

    def test_all_methods_reproduce_every_embedded_report(self):
        for scope in ("channel", "berths"):
            item = self.data[scope]
            policy, events = parse(item["source"])
            self.assertEqual(item["notices"], {e.id: e.evidence for e in events[5:]})
            self.assertEqual(item["receipts"], {g: receipt(policy, events, g) for g in demo.GOALS})
            opening = [dict(kind="commit", events=[e.id for e in events[:5]])]
            self.assertEqual(item["opening"], opening)
            before = Journal(policy, "ferries", events[:5], boundaries=opening)
            saved = Watch(before, demo.GOALS)
            targets = set()
            for mode, row in item["histories"].items():
                width = 1 if mode == "singles" else 2
                suffix = [
                    dict(
                        kind="gap" if mode == "gaps" else "commit",
                        events=[e.id for e in events[i : i + width]],
                    )
                    for i in range(5, len(events), width)
                ]
                after = Journal(policy, "ferries", events, boundaries=opening + suffix)
                targets.add(after.pin)
                self.assertEqual(row["plan"], saved.plan(after, target=after.pin))
                for strategy in ("auto", "batch", "incremental"):
                    with self.subTest(scope=scope, mode=mode, strategy=strategy):
                        current, actual = saved.advance(
                            after.update(before.pin, cached=True),
                            target=after.pin,
                            cache=events,
                            strategy=strategy,
                        )
                        self.assertEqual(actual, row["report"])
                        self.assertEqual(
                            {g: current.receipt(g) for g in demo.GOALS}, item["receipts"]
                        )
                expected = [dict(**s, changes={}) for s in suffix]
                for goal, answer in row["report"]["answers"].items():
                    truth = trace_visibility(
                        (policy, events[:5]), (policy, events), goal, boundaries=suffix
                    )
                    keys = ("before", "after", "findings", "evidence_changed")
                    self.assertEqual(answer, {k: truth[k] for k in keys})
                    for end, step in zip(expected, truth["steps"], strict=True):
                        if step["change"] != "none":
                            end["changes"][goal] = {k: step[k] for k in ("status", "change")}
                self.assertEqual(row["report"]["steps"], expected)
            self.assertEqual(len(targets), 3)

    def test_offline_and_inert_data(self):
        with redirect_stdout(StringIO()) as output:
            demo.main()
        self.assertEqual(output.getvalue(), self.page + "\n")
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("style", "script"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            checksum = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)
        for name, options in (("scope", ("channel", "berths")), ("history", demo.HISTORY)):
            for value in options:
                self.assertIn(f'name="{name}" value="{value}"', self.page)
        sample = "</script><script>alert(1)</script>"
        payload = dict(self.data, source=sample)
        with patch.object(demo, "_replay", return_value=payload):
            page = demo.render()
        self.assertNotIn(sample, page)
        self.assertEqual(embedded(page), payload)
