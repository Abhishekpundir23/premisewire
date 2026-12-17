"""Check recorded SQLite confirmations and the public replay independently."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import review_desk_demo as demo
from premisewire import WireError, canonical
from premisewire.observer import RunObserver, build_feed
from premisewire.review_desk import ReviewDesk
from premisewire.tracked import TrackedTurnStore


class ReviewDeskDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo.records()

    def test_cli_inputs_reproduce_the_prepared_queue_and_first_page(self):
        def export(key):
            raw = subprocess.check_output(
                [sys.executable, "-m", "examples.review_desk_demo", "--emit", key], timeout=20
            )
            self.assertEqual(raw, (canonical(json.loads(raw)) + "\n").encode())
            return json.loads(raw)

        feed, notes = export("feed"), export("notes")
        self.assertEqual((feed, notes), demo.fixtures())
        self.assertEqual([n["version"] for n in notes], [1] * 3)
        pin = "40a61339c6e99db603ea5f7ad32097cc65186701aca7da608a3284e408468427"
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.db"
            TrackedTurnStore.create(path)
            RunObserver(path).apply(feed, case_id="desk", expected=pin)
            desk = ReviewDesk(path)
            host = dict(case_id="desk", reviewer="mira")
            for event in self.data["stories"]["1"][:2]:
                rows = desk.prepare(feed, expected=pin, notes=notes, **host)
                projection = [{k: v for k, v in row.items() if k != "ticket"} for row in rows]
                self.assertEqual(projection, event["rows"]["mira"])
                if event["step"] == 1:
                    shown = [dict(id=rows[0]["id"], ticket=rows[0]["ticket"])]
                    self.assertEqual(
                        desk.confirm(shown=shown, **host), [dict(id="brief", outcome="saved")]
                    )

    def test_each_display_matches_the_rows_that_reached_each_screen(self):
        self.assertEqual(list(self.data["stories"]), ["1", "2", "3"])
        self.assertEqual(self.data["reviewers"], ["mira", "dev"])
        fields = {
            "brief": ["status"],
            "receipt": ["receipt_current"],
            "handoff": ["receipt_current", "status"],
        }
        self.assertEqual([n["id"] for n in self.data["notes"]], list(fields))
        for size, story in self.data["stories"].items():
            self.assertEqual([e["step"] for e in story], list(range(1, 8)))
            self.assertEqual([e["revision"] for e in story], [2] * 4 + [3] * 3)
            self.assertEqual(
                [e["outcome"] for e in story],
                ["prepared", "saved", "duplicate", "saved", "published", "saved", "rejected"],
            )
            self.assertEqual([e["count"] for e in story], [0, int(size), int(size), 3, 0, 3, 0])
            for event in story:
                step = event["step"]
                for who in ("mira", "dev"):
                    results = event["rows"][who]
                    self.assertEqual([r["id"] for r in results], list(fields))
                    for index, row in enumerate(results):
                        # R2 changes both facts. R3 restores the verdict, while the
                        # R1 receipt stays obsolete. Only Mira returns at R3.
                        saw_r2 = (step >= 2 and index < int(size)) if who == "mira" else step >= 4
                        saw_r3 = who == "mira" and step >= 6
                        open_at_r2 = saw_r2 and (step < 5 or row["id"] == "receipt")
                        expected = "open" if saw_r3 or open_at_r2 else "new"
                        self.assertEqual(
                            row,
                            dict(
                                id=row["id"],
                                action="ask",
                                reason="changed",
                                changed=fields[row["id"]],
                                attention=expected,
                            ),
                            (size, step, who, row["id"]),
                        )

    def test_real_retry_and_late_reply_use_the_original_confirmation(self):
        requests = []
        confirm = ReviewDesk.confirm

        def observe(desk, *, case_id, reviewer, shown):
            requests.append((reviewer, shown))
            return confirm(desk, case_id=case_id, reviewer=reviewer, shown=shown)

        with TemporaryDirectory() as tmp, patch.object(ReviewDesk, "confirm", observe):
            path = Path(tmp) / "desk #.db"
            story = demo._story(path, 2)
            head = RunObserver(path).head(case_id="desk")
        self.assertEqual(
            head["digest"], build_feed(case_id="desk", samples=demo._history())["digest"]
        )
        first, retry, other, latest, late = requests
        self.assertEqual(first, retry)
        self.assertEqual(first, late)
        self.assertEqual(first[0], "mira")
        self.assertEqual(other[0], "dev")
        self.assertEqual([r["id"] for r in first[1]], ["brief", "receipt"])
        self.assertEqual(len(other[1]), 3)
        self.assertEqual(len(latest[1]), 3)
        self.assertEqual(story[1]["rows"], story[2]["rows"])
        self.assertEqual(story[5]["rows"], story[6]["rows"])

    def test_successful_or_unexpected_failure_on_a_late_reply_stops_the_replay(self):
        confirm = ReviewDesk.confirm
        for failure in (None, WireError("database unavailable")):
            calls = []

            def inject(desk, *, case_id, reviewer, shown, failure=failure, calls=calls):
                calls.append(shown)
                if len(calls) == 5:
                    if failure is not None:
                        raise failure
                    return []
                return confirm(desk, case_id=case_id, reviewer=reviewer, shown=shown)

            with (
                TemporaryDirectory() as tmp,
                patch.object(ReviewDesk, "confirm", inject),
                self.assertRaisesRegex(
                    WireError if failure else ValueError,
                    "database unavailable" if failure else "unexpectedly succeeded",
                ),
            ):
                demo._story(Path(tmp) / "test.db", 1)
            self.assertEqual(len(calls), 5)

    def test_html_does_not_embed_private_desk_state(self):
        raw = subprocess.check_output(
            [sys.executable, "-m", "examples.review_desk_demo"], timeout=30
        )
        page = raw.decode()
        self.assertEqual(page, demo.render())
        data = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(data), self.data)
        self.assertEqual(data, canonical(self.data))
        self.assertNotRegex(
            page, r"ticket|checkpoint|fingerprint|baseline|digest|[0-9a-f]{40}|https?://"
        )
        self.assertNotIn("innerHTML", page)
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        marker = "</script><script>__SCRIPT_HASH__"
        with patch.object(demo, "records", return_value={"label": marker}):
            self.assertNotIn(marker, demo.render())
