"""Drive every pair of displays in the offline updates desk."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import review_updates_demo as desk


class ReviewUpdatesDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = desk.records()

    def test_exported_default_inputs_reproduce_the_desk(self):
        from premisewire.recheck import review_updates

        def emit(key):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-m", "examples.review_updates_demo", "--emit", key],
                    timeout=20,
                )
            )

        feed, notes = emit("feed"), emit("notes")
        self.assertEqual(len(feed["samples"]), 5)
        self.assertEqual([n["seen"]["revision"] for n in notes], [3] * 3)
        self.assertEqual((feed, notes), desk.fixtures())
        rows = review_updates(feed, case_id="desk", expected=feed["digest"], notes=notes)
        projection = [{k: v for k, v in r.items() if k != "checkpoint"} for r in rows]
        self.assertEqual(projection, self.data["steps"][4]["decisions"]["3"])

    def test_timeline_agrees_with_synthetic_build_jobs(self):
        history = desk._history()
        self.assertEqual(len(history), 7)
        self.assertEqual(
            [sample and sample["jobs"]["Tests"]["conclusion"] for sample in history],
            ["success", "failure", "failure", "success", "failure", None, "failure"],
        )
        self.assertEqual(history[4], history[6])
        self.assertEqual(
            [s["title"] for s in self.data["steps"]],
            ["Passed", "Failed", "Failed", "Passed", "Failed", "Offline", "Back"],
        )

    def test_attention_depends_on_the_full_interval_and_each_notes_scope(self):
        # The R1 receipt stops being current at R2. Subsequent attempts can
        # change the verdict again, but cannot make that receipt current.
        changes = {"brief": {2, 4, 5}, "receipt": {2}, "handoff": {2, 4, 5}}
        fields = {
            "brief": ["status"],
            "receipt": ["receipt_current"],
            "handoff": ["receipt_current", "status"],
        }
        self.assertEqual([n["id"] for n in self.data["notes"]], list(fields))
        for revision, step in enumerate(self.data["steps"], 1):
            self.assertEqual(step["revision"], revision)
            self.assertEqual(set(step["decisions"]), {str(i) for i in range(revision + 1)})
            for seen, rows in step["decisions"].items():
                self.assertEqual([row["id"] for row in rows], list(fields))
                for row in rows:
                    key = row["id"]
                    events = changes[key] | {6, 7}
                    fresh = any(int(seen) < event <= revision for event in events)
                    attention = "new" if fresh else "open"
                    if revision == 1:
                        action, reason, attention = "retain", "unchanged", "clear"
                    elif revision == 6:
                        action, reason = "wait", "unavailable"
                    elif revision == 7:
                        action, reason = "ask", "interrupted"
                    else:
                        action, reason = "ask", "changed"
                    self.assertEqual(
                        row,
                        dict(
                            id=key,
                            action=action,
                            reason=reason,
                            changed=fields[key] if reason == "changed" else [],
                            attention=attention,
                        ),
                        (key, seen, revision),
                    )

    def test_same_instruction_can_mean_a_repeat_or_a_new_recovery(self):
        steps = self.data["steps"]
        repeat = steps[2]["decisions"]["2"][0]
        recovery = steps[3]["decisions"]["3"][0]
        skipped = steps[4]["decisions"]["3"][0]
        self.assertEqual(repeat["attention"], "open")
        self.assertEqual(recovery, dict(repeat, attention="new"))
        self.assertEqual(skipped, recovery)
        self.assertEqual(steps[4]["decisions"]["3"][1]["attention"], "open")

    def test_self_contained_page_embeds_no_captures_or_host_checkpoints(self):
        page = subprocess.check_output(
            [sys.executable, "-m", "examples.review_updates_demo"], timeout=20
        ).decode()
        self.assertEqual(page, desk.render())
        raw = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(raw), self.data)
        for word in (
            "fingerprint",
            "digest",
            "checkpoint",
            "baseline",
            "supported",
            "refuted",
            "jobs",
        ):
            self.assertNotIn(word, raw)
        self.assertNotRegex(raw, r"[a-f0-9]{40}")
        self.assertNotIn("innerHTML", page)
        self.assertNotRegex(page, r"https?://")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        text = "</script><script>__STYLE_HASH__"
        with patch.object(desk, "records", return_value={"text": text}):
            self.assertNotIn(text, desk.render())
