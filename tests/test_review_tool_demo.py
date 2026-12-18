"""Check the recorded review sessions and replay the exported case on real stdio."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import review_tool_demo as demo
from premisewire import canonical


class ReviewToolDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessions = demo.records()

    def test_both_reviewers_and_all_post_startup_changes(self):
        def change(revision, **fields):
            return dict(kind="change", revision=revision, fields=fields)

        causes = {
            "mira": {
                "brief": change(3, status=["refuted", "supported"]),
                "audit": change(2, receipt_current=[True, False]),
                "handoff": dict(kind="withheld"),
            },
            "jo": {
                "brief": change(2, status=["supported", "refuted"]),
                "audit": None,
                "handoff": dict(kind="withheld"),
            },
        }
        self.assertEqual(self.sessions.keys(), causes.keys())
        errors = set()
        for reviewer, scenarios in self.sessions.items():
            self.assertEqual(
                set(scenarios), {"current", "revoke", "confirm", "damage", "unavailable", "publish"}
            )
            for event, calls in scenarios.items():
                self.assertEqual(calls.keys(), causes[reviewer].keys())
                for note, call in calls.items():
                    with self.subTest(reviewer=reviewer, event=event, note=note):
                        request, reply = json.loads(call["request"]), json.loads(call["reply"])
                        self.assertEqual(request["method"], "tools/call")
                        self.assertEqual(request["params"]["name"], "get_review_cause")
                        self.assertEqual(request["params"]["arguments"], {"id": note})
                        self.assertEqual(request["id"], reply["id"])
                        result = reply["result"]
                        self.assertIs(result["isError"], event != "current")
                        self.assertEqual(len(result["content"]), 1)
                        text = result["content"][0]["text"]
                        if event == "current":
                            cause = causes[reviewer][note]
                            data = dict(id=note, attention="new" if cause else "open", cause=cause)
                            self.assertEqual(result["structuredContent"], data)
                            self.assertEqual(json.loads(text), data)
                        else:
                            self.assertNotIn("structuredContent", result)
                            errors.add(text)
        self.assertEqual(errors, {"Review unavailable. Ask the host to refresh the review."})

    def test_export_is_directly_usable_and_never_overwrites_existing_files(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "synthetic case #1"
        export = [sys.executable, "-m", "examples.review_tool_demo", "--write-case", path]
        self.assertEqual(subprocess.check_output(export, timeout=20), b"")
        files = {p.name: p.read_bytes() for p in path.iterdir()}
        self.assertEqual(
            set(files), {"expected.txt", "feed.json", "packets.json", "pending.json", "desk.db"}
        )
        again = subprocess.run(export, timeout=20, capture_output=True)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn(b"new or empty directory", again.stderr)
        self.assertEqual(files, {p.name: p.read_bytes() for p in path.iterdir()})
        pin = files["expected.txt"].decode().strip()
        self.assertEqual(pin, json.loads(files["feed.json"])["digest"])
        self.assertEqual({p["reviewer"] for p in json.loads(files["pending.json"])}, {"mira"})
        calls = list(self.sessions["mira"]["current"].values())
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "mcp",
                path / "feed.json",
                "--case",
                "reviewtool",
                "--expected",
                pin,
                "--reviewer",
                "mira",
                "--database",
                path / "desk.db",
                "--packets",
                path / "packets.json",
                "--pending",
                path / "pending.json",
            ],
            input="".join(r["request"] for r in calls).encode(),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        self.assertEqual(proc.stdout, "".join(r["reply"] for r in calls).encode())

    def test_self_contained_replay_without_host_records(self):
        page = subprocess.check_output(
            [sys.executable, "-m", "examples.review_tool_demo"], timeout=20
        ).decode()
        data = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(data, canonical(self.sessions))
        self.assertNotRegex(
            data, r"fingerprint|baseline|checkpoint|ticket|grant|\bcontext\b|[a-f0-9]{64}"
        )
        self.assertNotRegex(page, r"https?://|innerHTML")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        marker = "</script><script>__SCRIPT_HASH__"
        with patch.object(demo, "records", return_value={"label": marker}):
            self.assertNotIn(marker, demo.render())

    def test_replay_must_really_invalidate_the_queue(self):
        with (
            patch.object(demo, "_change"),
            self.assertRaisesRegex(ValueError, "unexpected review tool outcome"),
        ):
            demo.records()
