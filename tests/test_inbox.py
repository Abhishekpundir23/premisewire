"""Check request identity, publication order, restart discovery and delivery semantics."""

import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    ReplyInbox,
    WireError,
    canonical,
    capture_network,
    issue_reply,
    verify_reply,
)
from premisewire.reply import MAX_REPLY

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{stem}.pwn" for stem in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (file.read_text(encoding="utf-8") for file in (_A, _B, _C))
_REVIEW = dict(before=_BEFORE, reviewed=_REVIEWED, node="qa", request="qa-29")
_REPLY = issue_reply(**_REVIEW)


class InboxTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "decisions ? #.sqlite"
        self.box = ReplyInbox(self.path)
        self.head = self.box.publish(_REVIEWED, expected_revision=0)

    def deliver(self, data=_REPLY, **kwargs):
        return self.box.deliver(data, request="qa-29", **kwargs)

    def test_only_first_publication_may_create_the_file(self):
        for path in ("", "-", ":memory:", None):
            with self.assertRaises(WireError):
                ReplyInbox(path)
        other = self.path.with_name("other.db")
        empty = ReplyInbox(other)
        for operation in (
            empty.checkpoint,
            empty.pending,
            lambda: empty.status("qa-29"),
            lambda: empty.deliver(_REPLY, request="qa-29"),
            lambda: empty.register(**_REVIEW),
            lambda: empty.publish(_REVIEWED, expected_revision=1),
            lambda: empty.publish("invalid", expected_revision=0),
        ):
            with self.assertRaises(WireError):
                operation()
            self.assertFalse(other.exists())
        with closing(sqlite3.connect(other)) as db, db:
            db.execute("CREATE TABLE unrelated (note TEXT)")
        with self.assertRaises(WireError):
            empty.publish(_REVIEWED, expected_revision=0)
        with closing(sqlite3.connect(other)) as db:
            self.assertEqual(
                db.execute("SELECT name FROM sqlite_master").fetchall(), [("unrelated",)]
            )

    def test_publish_rejects_forks_even_on_absent_and_unrelated_nodes(self):
        self.box.publish(_REVIEWED, expected_revision=1, unavailable=["docs"])
        self.box.register(**_REVIEW, unavailable=["docs"])
        for invalid in (
            _BEFORE,
            _LATEST.replace("Run 28", "Wrong run"),
            _LATEST.replace("Typo in", "Impossible typo in"),
            _LATEST.replace("parcel.42", "parcel.43"),
            _LATEST.replace("node build checks.pass", "node build notes"),
            _LATEST.replace("source editor guide.ready typo", "source editor guide.ready typo tag"),
            _LATEST.replace("use build as built", "use docs as built"),
            _LATEST.partition("node support")[0],
        ):
            with self.subTest(source=invalid[:40]), self.assertRaises(WireError):
                self.box.publish(invalid, expected_revision=2, unavailable=["docs"])
            self.assertEqual(self.box.checkpoint()["revision"], 2)
        self.assertEqual(self.box.status("qa-29")["state"], "pending")
        self.assertEqual(self.box.publish(_LATEST, expected_revision=2)["revision"], 3)

    def test_revision_is_strict_even_after_availability_returns_to_the_same_fingerprint(self):
        self.box.register(**_REVIEW)
        self.assertEqual(self.box.publish(_REVIEWED, expected_revision=1), self.head)
        self.box.publish(_REVIEWED, unavailable=["build"], expected_revision=1)
        result = self.deliver()
        self.assertEqual(result["outcome"], "blocked")
        self.assertEqual(result["delivery"]["required_action"], "request")
        self.assertIsNone(result["completion"])
        restored = self.box.publish(_REVIEWED, expected_revision=2)
        self.assertEqual(restored, self.head | {"revision": 3})
        for old in (0, 1, 2, 4, -1, True, "3", 3.0):
            with self.assertRaises(WireError):
                self.box.publish(_LATEST, expected_revision=old)
            with self.assertRaises(WireError):
                self.deliver(expected_revision=old)
        self.assertEqual(self.box.checkpoint(), restored)
        self.assertEqual(self.deliver(expected_revision=3)["outcome"], "recorded")
        with self.assertRaises(WireError):
            self.deliver(expected_revision=1)

    def test_idempotent_registration_cannot_rebind_a_pending_or_completed_request(self):
        pending = self.box.register(**_REVIEW)
        self.assertEqual(pending, self.box.register(**_REVIEW))
        for other in (
            dict(node="release"),
            dict(before=_REVIEWED),
            dict(reviewed=_LATEST),
            dict(unavailable=["support"]),
        ):
            with self.assertRaises(WireError):
                self.box.register(**(_REVIEW | other))
        self.deliver()
        self.box.publish(_LATEST, expected_revision=1)
        old = self.box.register(**_REVIEW)
        self.assertEqual(old, self.box.status("qa-29"))
        self.assertEqual(old["state"], "completed")
        with self.assertRaises(WireError):
            self.box.register(**(_REVIEW | dict(reviewed=_LATEST)))

    def test_unpublished_or_unsupported_reviews_never_register(self):
        for changes in (
            dict(request=""),
            dict(node="missing"),
            dict(reviewed=_LATEST),
            dict(unavailable=["qa"]),
            dict(unavailable=["support"]),
            dict(before=_REVIEWED, node="release"),
            dict(before=_LATEST),
        ):
            with self.assertRaises(WireError):
                self.box.register(**(_REVIEW | changes))
        self.assertEqual(self.box.pending(), {"requests": [], "next": None})

    def test_only_an_exact_expected_reply_can_be_recorded_or_retried(self):
        with self.assertRaises(WireError):
            self.deliver()
        self.box.register(**_REVIEW)
        self.box.register(**(_REVIEW | {"request": "qa-30"}))
        wire = canonical(_REPLY)
        for state in ("pending", "completed"):
            for invalid in (
                wire + "\n\n",
                b"\xff",
                wire * 4,
                _REPLY | {"request": "qa-30"},
                _REPLY | {"extra": ""},
                _REPLY | {"status": None},
                _REPLY | {"action": "keep"},
                None,
            ):
                with self.assertRaises(WireError):
                    self.deliver(invalid)
            for key in ([], "", False, "qa-30", "missing"):
                with self.assertRaises(WireError):
                    self.box.deliver(_REPLY, request=key)
            self.assertEqual(self.box.status("qa-29")["state"], state)
            result = self.deliver((wire + "\n").encode())
            self.assertEqual(result["outcome"], "recorded" if state == "pending" else "duplicate")
        self.assertEqual(self.box.status("qa-30")["state"], "pending")

    def test_completed_reply_rechecks_at_newer_checkpoint_without_reopening(self):
        self.box.register(**_REVIEW)
        saved = self.deliver()["completion"]
        self.assertEqual(saved["revision"], 1)
        for rev, absent, state in ((2, [], "stale"), (3, ["build"], "blocked")):
            self.box.publish(_LATEST, expected_revision=rev - 1, unavailable=absent)
            retry = ReplyInbox(self.path).deliver(_REPLY, request="qa-29")
            self.assertEqual(retry["outcome"], "duplicate")
            self.assertEqual(retry["revision"], rev)
            self.assertEqual(retry["delivery"]["state"], state)
            self.assertEqual(
                retry["delivery"],
                verify_reply(_REPLY, **_REVIEW, latest=_LATEST, unavailable=absent),
            )
            self.assertEqual(retry["completion"], saved)
            self.assertEqual(self.box.status("qa-29")["completion"], saved)
            self.assertEqual(self.box.pending()["requests"], [])

    def test_late_reply_does_not_complete_the_next_request_or_its_own(self):
        self.box.register(**_REVIEW)
        self.box.publish(_LATEST, expected_revision=1)
        new = _REVIEW | dict(request="qa-30", reviewed=_LATEST)
        self.box.register(**new)
        late = self.deliver()
        self.assertTrue(late["delivery"]["same_action"])
        self.assertEqual(late["outcome"], "stale")
        self.assertIsNone(late["completion"])
        self.assertEqual(
            self.box.deliver(issue_reply(**new), request="qa-30")["outcome"], "recorded"
        )
        self.assertEqual(self.box.register(**_REVIEW)["state"], "pending")
        self.assertEqual(self.deliver(), late)

    def test_superseded_reply_stays_closed_even_if_original_evidence_returns(self):
        self.box.register(**_REVIEW)
        other = _REVIEWED.replace("node qa ", 'ci:4 + checks.pass "Disputed"\nnode qa ')
        restored = other.replace("node qa ", 'ci:5 - ci:4 "Withdrawn"\nnode qa ')
        self.box.publish(other, expected_revision=1)
        self.assertEqual(self.deliver()["outcome"], "stale")
        new = _REVIEW | dict(request="second", reviewed=other, replaces="qa-29")
        pending = self.box.register(**new)
        self.assertEqual(pending["replaces"], "qa-29")
        self.assertEqual(self.box.register(**new), pending)
        self.box.publish(restored, expected_revision=2)
        self.assertEqual(self.box.register(**new), pending)
        self.assertEqual(self.box.register(**_REVIEW)["state"], "superseded")
        self.assertEqual(self.box.status("qa-29")["superseded_by"], "second")
        reply = self.deliver()
        self.assertTrue(reply["delivery"]["current"])
        self.assertEqual(reply["outcome"], "superseded")
        self.assertEqual(reply["superseded_by"], "second")
        self.assertIsNone(reply["completion"])
        self.assertEqual([r["request"] for r in self.box.pending()["requests"]], ["second"])
        with self.assertRaises(WireError):
            self.deliver(_REPLY | dict(node="docs"))
        last = _REVIEW | dict(request="third", reviewed=restored)
        self.box.register(**last, replaces="second")
        self.assertEqual(
            self.box.deliver(issue_reply(**last), request="third")["outcome"], "recorded"
        )
        self.assertEqual(self.box.pending()["requests"], [])
        self.assertEqual(self.box.status("second")["superseded_by"], "third")

    def test_failed_replacement_neither_creates_a_request_nor_closes_original(self):
        pending = self.box.register(**_REVIEW)
        new = _REVIEW | dict(request="second", replaces="qa-29")
        for changes in (
            dict(replaces="missing"),
            dict(replaces="second"),
            dict(replaces=True),
            dict(node="release"),
            dict(before=_REVIEWED),
            dict(reviewed=_LATEST),
        ):
            with self.assertRaises(WireError):
                self.box.register(**(new | changes))
            with self.assertRaisesRegex(WireError, "unknown request"):
                self.box.status("second")
            self.assertEqual(self.box.status("qa-29"), pending)
        self.deliver()
        with self.assertRaisesRegex(WireError, "pending"):
            self.box.register(**new)
        with self.assertRaisesRegex(WireError, "unknown request"):
            self.box.status("second")
        self.assertEqual(self.box.status("qa-29")["state"], "completed")

    def test_renewed_and_missing_in_shared_branches(self):
        review = _REVIEW | dict(node="coordinator")
        self.box.register(**review)
        reply = issue_reply(**review)
        self.box.publish(_LATEST, expected_revision=1, unavailable=["release", "qa", "support"])
        result = self.deliver(reply)
        self.assertEqual(result["delivery"]["origins"], ["build", "qa", "release"])
        self.assertEqual(result["delivery"]["missing"], ["qa", "release"])
        self.assertEqual(result["outcome"], "blocked")
        self.box.publish(_LATEST, expected_revision=2)
        self.assertEqual(self.deliver(reply)["outcome"], "stale")

    def test_restart_can_discover_pending_work_in_bounded_pages_without_payloads(self):
        for request in ("c", "a", "b"):
            self.box.register(**(_REVIEW | dict(request=request)))
        restarted = ReplyInbox(self.path)
        first = restarted.pending(limit=2)
        self.assertEqual(first["next"], "b")
        self.assertEqual([r["request"] for r in first["requests"]], ["a", "b"])
        self.assertEqual(
            first["requests"][0],
            {
                "request": "a",
                "node": "qa",
                "before_snapshot": capture_network(_BEFORE)["fingerprint"],
                "reviewed_snapshot": self.head["snapshot"],
            },
        )
        last = restarted.pending(after=first["next"], limit=2)
        self.assertEqual([r["request"] for r in last["requests"]], ["c"])
        self.assertIsNone(last["next"])
        self.assertEqual(restarted.pending(after="c")["requests"], [])
        for invalid in (
            dict(after=""),
            dict(after=1),
            dict(limit=0),
            dict(limit=True),
            dict(limit=1001),
        ):
            with self.assertRaises(WireError):
                restarted.pending(**invalid)
        self.assertNotIn(b"Lab approved", self.path.read_bytes())
        self.assertNotIn(b"Run 29", self.path.read_bytes())


class InboxCliTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "reviews.db"

    def command(self, op, *args, code=0, data=b""):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", "inbox", op, self.path, *args],
            input=data,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        if code == 2:
            self.assertEqual(run.stdout, b"")
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertTrue(run.stderr)
            return
        self.assertFalse(run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(run.stdout, canonical(result).encode() + b"\n")
        return result

    def test_persistent_commands_and_only_a_new_record_exits_zero_on_delivery(self):
        req = ["--request", "qa-29"]
        head = self.command("publish", "-", "--expect-revision", "0", data=_B.read_bytes())
        self.assertEqual(head, self.command("checkpoint"))
        self.command("register", _A, _B, "qa", *req)
        self.assertEqual(self.command("pending", "--limit", "1")["requests"][0]["request"], "qa-29")
        wire = canonical(_REPLY).encode()
        self.command("deliver", "-", *req, "--expect-revision", "2", data=wire, code=2)
        for invalid in (b"{}", b"x" * (MAX_REPLY + 1)):
            self.command("deliver", "-", *req, data=invalid, code=2)
        delivery = self.command("deliver", "-", *req, data=wire)
        self.assertEqual(delivery["outcome"], "recorded")
        self.command("publish", _C, "--expect-revision", "1")
        retry = self.command("deliver", "-", *req, data=wire, code=1)
        self.assertEqual(retry["outcome"], "duplicate")
        self.assertEqual(retry["delivery"]["state"], "stale")
        self.assertEqual(self.command("status", *req)["completion"], delivery["completion"])

    def test_invalid_and_held_inputs(self):
        self.command("status", "--request", "missing", code=2)
        self.assertFalse(self.path.exists())
        req = ["--request", "qa-29"]
        self.command("publish", _B, code=2)
        self.command("publish", _B, "--expect-revision", "0")
        self.command("register", "-", "-", "qa", *req, code=2)
        self.command("register", _A, _B, "qa", *req)
        wire = canonical(_REPLY).encode()
        for rev, extra, expected in (
            ("1", ["--unavailable", "build"], "blocked"),
            ("2", [], "stale"),
        ):
            self.command("publish", _C, "--expect-revision", rev, *extra)
            result = self.command("deliver", "-", *req, data=wire, code=1)
            self.assertEqual(result["outcome"], expected)
        self.assertEqual(self.command("status", *req)["state"], "pending")

    def test_replaced_id_is_never_a_fresh_completion(self):
        self.command("publish", _B, "--expect-revision", "0")
        self.command("register", _A, _B, "qa", "--request", "qa-29")
        self.command("register", _A, _B, "qa", "--request", "qa-new", "--replaces", "qa-29")
        result = self.command(
            "deliver", "-", "--request", "qa-29", data=canonical(_REPLY).encode(), code=1
        )
        self.assertEqual(result["outcome"], "superseded")
        self.assertEqual(result["superseded_by"], "qa-new")
        self.assertEqual(self.command("pending")["requests"][0]["request"], "qa-new")
