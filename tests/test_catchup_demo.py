"""Match the offline catch-up view to every labelled history and simulated interruption."""

import json
import unittest
from base64 import b64encode
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import pairwise
from unittest.mock import patch

from examples import catchup_demo as demo


def embedded(page):
    start = '<script type="application/json" id="demo">'
    return json.loads(page.split(start, 1)[1].split("</script>", 1)[0])


class CatchUpDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.study = cls.data["study"]
        cls.rows = {(row["key"], row["epoch"]): row for row in cls.study["rows"]}

    def test_cli_replays_the_unmeasured_windows(self):
        with (
            patch.object(demo, "study", return_value=self.study) as study,
            redirect_stdout(StringIO()) as out,
        ):
            demo.main()
        study.assert_called_once_with(details=True)
        self.assertEqual(out.getvalue(), self.page + "\n")
        self.assertEqual(self.data["notes"], demo.NOTES)
        self.assertEqual(len(self.rows), self.study["windows"])
        self.assertEqual(len(self.rows), 144)
        self.assertEqual(Counter(key for key, _ in self.rows), {key: 2 for key, _ in self.rows})
        self.assertEqual({end for _, end in self.rows}, {4, 5})

    def test_initial_rerun_note_keeps_the_disappearing_conflict(self):
        row = self.rows["b1-recovered1", 4]
        self.assertEqual(
            [step["answers"]["release.approved"] for step in row["steps"]],
            ["supported", "conflict", "conflict", "supported"],
        )
        self.assertNotIn("recovery", row["endpoint"])
        self.assertIn("recovery", row["catchup"])
        pending = next(n for n in row["pending"] if n["id"] == "recovery")
        self.assertEqual(pending["updates"], 2)
        self.assertEqual(
            pending["changes"],
            [
                dict(
                    goal="release.approved",
                    baseline="supported",
                    current="supported",
                    observed=["conflict", "supported"],
                )
            ],
        )
        self.assertIn("recovery", self.rows["b1-recovered1", 5]["endpoint"])

    def test_summaries_and_shortcuts_match_all_answer_transitions(self):
        required = missed = checks = 0
        for row in self.rows.values():
            states = [s["answers"] for s in row["steps"]]
            entries = {entry["id"]: entry for entry in row["pending"]}
            self.assertEqual(row["epoch"], len(states))
            self.assertEqual(row["sizes"]["catchup"]["stamp"], 32 * (len(states) - 1))
            for note in self.data["notes"]:
                key = note["id"]
                epochs = [
                    i
                    for i, (left, right) in enumerate(pairwise(states), 2)
                    if any(left[g] != right[g] for g in note["goals"])
                ]
                ends = any(states[0][g] != states[-1][g] for g in note["goals"])
                self.assertEqual(key in row["endpoint"], ends)
                for method in ("catchup", "expected", "sequential", "replay"):
                    self.assertEqual(key in row[method], bool(epochs))
                self.assertEqual(key in entries, bool(epochs))
                if epochs:
                    entry = entries[key]
                    self.assertEqual(
                        (entry["first_epoch"], entry["last_epoch"], entry["updates"]),
                        (epochs[0], epochs[-1], len(epochs)),
                    )
                required += bool(epochs)
                missed += bool(epochs) and not ends
                checks += 1
        self.assertEqual((required, missed, checks), (486, 120, 576))
        self.assertEqual(self.study["required"], required)
        self.assertEqual(self.study["methods"]["endpoint"]["missed"], missed)

    def test_rejected_attempts_denials_and_retries_have_separate_outcomes(self):
        controls = dict(omission="rejected", reorder="rejected", withdraw="deny", retry="duplicate")
        self.assertEqual(self.study["partial_updates"], 0)
        for row in self.rows.values():
            self.assertEqual(row["controls"], controls)
        self.assertEqual(self.study["controls"], dict.fromkeys(controls, len(self.rows)))

    def test_offline_view_pins_code_escapes_input_and_excludes_tickets(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        self.assertNotRegex(
            self.page, r'"(?:ticket|receipt|samples|jobs|timing|approval)"\s*:|[a-f0-9]{64}'
        )
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        attack = "</script><script>oops()</script>"
        record = {"pending": [{"ticket": "hidden", "id": attack}]}
        with patch.object(demo, "study", return_value={"rows": [record]}):
            page = demo.render()
        self.assertNotIn(attack, page)
        self.assertEqual(embedded(page)["study"]["rows"], [dict(pending=[dict(id=attack)])])
