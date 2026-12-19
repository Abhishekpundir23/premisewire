"""Check the decision and permission boundaries of the offline rollout viewer."""

import json
import unittest
from base64 import b64encode
from collections import Counter
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import rollout_demo as demo


def embedded(page):
    tag = '<script type="application/json" id="demo">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class RolloutDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)

    def test_canonical_cli_and_deterministic_rows(self):
        with (
            patch.object(demo, "study", return_value=self.data["study"]) as replay,
            redirect_stdout(StringIO()) as out,
        ):
            demo.main()
        replay.assert_called_once_with(details=True)
        self.assertEqual(out.getvalue(), self.page + "\n")
        self.assertEqual(self.data["notes"], demo.NOTES)
        self.assertEqual(
            Counter(row["scenario"] for row in self.data["study"]["rows"]),
            dict(rule=72, source=72, evidence=72, partial=6, withdraw=6, interrupt=6),
        )

    def test_note_changes_are_in_goal_order(self):
        saved = self.data["notes"]
        study = self.data["study"]
        counts = Counter()
        for row in study["rows"]:
            if row["outcome"] == "deny":
                counts["withheld"] += len(saved)
                continue
            for note, definition in zip(row["notes"], saved, strict=True):
                self.assertEqual(note["id"], definition["id"])
                changes = [
                    dict(goal=goal, before=row["before"][goal], after=row["after"][goal])
                    for goal in definition["goals"]
                    if row["before"][goal] != row["after"][goal]
                ]
                self.assertEqual(note["changes"], changes)
                self.assertEqual(note["action"], "reopen" if changes else "renew")
                counts[note["action"]] += 1
        for name, count in counts.items():
            self.assertEqual(count, study["methods"]["indexed"][name])
        self.assertEqual(sum(counts.values()), study["notes"])

    def test_default_case_changes_just_one_release_answer(self):
        row = next(r for r in self.data["study"]["rows"] if r["key"] == "b1-steady1-rule")
        note = next(n for n in row["notes"] if n["id"] == "release")
        self.assertEqual(
            note["changes"],
            [dict(goal="review.required", before="refuted", after="supported")],
        )
        self.assertEqual(row["before"]["release.approved"], row["after"]["release.approved"])
        self.assertEqual(sum(n["action"] == "reopen" for n in row["notes"]), 2)

    def test_denied_rows_disclose_no_answers(self):
        denied = [row for row in self.data["study"]["rows"] if row["outcome"] == "deny"]
        self.assertEqual(len(denied), 12)
        for row in denied:
            self.assertEqual((row["notes"], row["before"], row["after"]), ([], {}, {}))
        self.assertNotRegex(self.page, r'"(?:receipt|stamp|samples|jobs|timing_ns)"\s*:')

    def test_pinned_style_script_and_escaped_data(self):
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        attack = "</script><script>oops()</script>"
        with patch.object(demo, "study", return_value={"text": attack}):
            altered = demo.render()
        self.assertNotIn(attack, altered)
        self.assertEqual(embedded(altered)["study"]["text"], attack)
