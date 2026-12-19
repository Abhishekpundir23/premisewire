"""Check both supplied inboxes and every displayed possibility against receipt replay."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import groupby, permutations
from pathlib import Path
from unittest.mock import patch

from examples import changes_demo as demo
from premisewire import parse, receipt


def embedded(page):
    start = '<script type="application/json" id="demo">'
    return json.loads(page.split(start, 1)[1].split("</script>", 1)[0])


def replay(policy, events, order):
    prior = receipt(policy, [], demo.GOAL)
    observed, steps = [], []
    for key in order:
        observed.append(events[key])
        current = receipt(policy, observed, demo.GOAL)
        if prior["status"] != current["status"]:
            change = "verdict"
        elif prior["facts"] != current["facts"]:
            change = "evidence"
        else:
            change = "none"
        steps.append(dict(event=key, status=current["status"], change=change))
        prior = current
    return steps


class ChangesDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.policy, events = parse((demo.FIXTURES / "after.pw").read_text(encoding="utf-8"))
        cls.events = {e.id: e for e in events}

    def test_cli_reproduces_the_meeting_from_the_transfer_corpus(self):
        with redirect_stdout(StringIO()) as out:
            demo.main()
        self.assertEqual(out.getvalue(), self.page + "\n")
        corpus = Path(__file__).parents[1] / "experiments/transfer/cases.json"
        group, case = next(
            (group, case)
            for group in json.loads(corpus.read_bytes())
            for case in group["cases"]
            if case["id"] == "r3268"
        )
        self.assertEqual(parse(group["policy"]), (self.policy, ()))
        self.assertEqual(self.data["goal"], group["goal"])
        self.assertEqual((self.data["start"], self.data["end"]), ("unknown", case["expected"]))
        self.assertEqual(self.data["messages"], {r["id"]: r["text"] for r in case["reports"]})
        for row in case["reports"]:
            event = self.events[row["id"]]
            if row["gold"] == "withdraw":
                self.assertEqual((event.kind, event.value), ("retract", row["ref"]))
            else:
                sign = "!" if row["gold"] == "no" else ""
                self.assertEqual((event.kind, event.value), ("assert", sign + row["atom"]))

    def test_only_one_inbox_sees_a_conflict_before_both_support_the_meeting(self):
        first, second = self.data["recorded"]
        for agent, steps in (("a", first), ("b", second)):
            order = json.loads((demo.FIXTURES / f"agent-{agent}.json").read_bytes())
            self.assertNotEqual(order, list(self.events))
            self.assertEqual(steps, replay(self.policy, self.events, order))
            self.assertEqual([s["change"] for s in steps], ["evidence"] * 2 + ["verdict"] * 3)
        self.assertEqual(
            [s["status"] for s in first],
            ["unknown", "unknown", "supported", "conflict", "supported"],
        )
        self.assertEqual(
            [s["status"] for s in second],
            ["unknown", "unknown", "refuted", "unknown", "supported"],
        )

    def test_exhaustive_replay_matches_counts_and_both_example_orders(self):
        findings = self.data["findings"]
        expected = {"conflict": 12, "returned": 14, "changed": 20, "evidence_only": 20}
        self.assertEqual(set(findings), set(expected))
        examples = {key: {True: [], False: []} for key in findings}
        for order in permutations(sorted(self.events)):
            venue = [key for key in order if key.startswith("venue:")]
            if venue != ["venue:1", "venue:2", "venue:3"]:
                continue
            steps = replay(self.policy, self.events, order)
            statuses = ["unknown", *(s["status"] for s in steps)]
            runs = [answer for answer, _ in groupby(statuses)]
            self.assertEqual(runs[-1], "supported")
            examples["conflict"]["conflict" in runs].append(steps)
            examples["returned"][len(runs) != len(set(runs))].append(steps)
            examples["changed"][len(runs) > 1].append(steps)
            examples["evidence_only"][any(s["change"] == "evidence" for s in steps)].append(steps)
        self.assertEqual(self.data["orders"], "20")
        for key, finding in findings.items():
            yes, no = examples[key][True], examples[key][False]
            self.assertEqual((len(yes), len(yes) + len(no)), (expected[key], 20))
            self.assertEqual(finding["count"], str(len(yes)))
            self.assertEqual(finding["result"], "sometimes" if no else "always")
            self.assertEqual(finding["yes"], yes[0])
            self.assertEqual(finding["no"], no[0] if no else None)

    def test_message_text_stays_inert_and_the_page_requires_no_external_resources(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        attack = "</script><script>oops()</script>"
        data = dict(self.data, messages={"desk:1": attack})
        with patch.object(demo, "_replay", return_value=data):
            page = demo.render()
        self.assertNotIn(attack, page)
        self.assertEqual(embedded(page), data)
