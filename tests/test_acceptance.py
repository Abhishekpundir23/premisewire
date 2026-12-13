"""The acceptance checkpoint is chosen by the same database that stores the result."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    AcceptanceLog,
    ReplyInbox,
    WireError,
    canonical,
    capture_network,
    issue_checkpoint,
    issue_reply,
    verify_acceptance,
    verify_reply,
)

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{name}.pwn" for name in ("before", "after", "latest"))
_BEFORE, _REVIEW, _LATEST = (p.read_text(encoding="utf-8") for p in (_A, _B, _C))
_ID = "qa-29"
_PAIR = dict(before=_BEFORE, reviewed=_REVIEW, node="qa", request=_ID)
_ROUTE = dict(authority="builds", destination="desk")
_REGISTER = dict(authority="builds", archive="desk")
_VERIFY = dict(**_PAIR, **_ROUTE, accepted=_REVIEW, revision=1)
_EMPTY = {"requests": [], "next": None}


def _rehash(record, **patch):
    fields = record | patch
    basis = [
        fields[k] for k in ("format", "authority", "destination", "reply", "revision", "snapshot")
    ]
    return fields | {"id": hashlib.sha256(canonical(basis).encode()).hexdigest()}


class AuthorityTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.box = ReplyInbox(self.root / "authority.db")
        self.log = AcceptanceLog(self.root / "archive.db")
        self.box.publish(_REVIEW, expected_revision=0)
        self.reply = issue_reply(**_PAIR)

    def decide(self):
        self.box.register(**_PAIR, **_REGISTER)
        return self.box.deliver(self.reply, request=_ID)["acceptance"]

    def test_replay_uses_acceptance_evidence_even_after_later_correction(self):
        record = self.decide()
        self.assertEqual(
            record["id"], "551ed68f44098ebefeee56cf5573d9a4cce838a9227350c86daef68634eeda70"
        )
        self.assertEqual(record["reply"], self.reply)
        self.assertNotIn("Lab approved", canonical(record))
        self.assertEqual(record, _rehash(record))
        self.assertEqual(self.box.outbox(), _EMPTY)
        self.assertEqual(self.box.unconfirmed()["requests"], [dict(request=_ID, **_ROUTE)])
        self.box.publish(_LATEST, expected_revision=1)
        box = ReplyInbox(self.box.path)
        retry = box.deliver(self.reply, request=_ID)
        self.assertEqual(retry["outcome"], "duplicate")
        self.assertFalse(retry["delivery"]["current"])
        self.assertEqual(retry["acceptance"], record)
        self.assertEqual(box.acceptance(_ID), record)
        expected = verify_reply(self.reply, **_PAIR, latest=_REVIEW)
        self.assertEqual(verify_acceptance(record, **_VERIFY), expected)
        self.assertEqual(retry["completion"]["delivery"], expected)
        with self.assertRaises(WireError):
            self.log.record(record, **(_VERIFY | dict(accepted=_LATEST)))
        self.assertFalse(self.log.path.exists())
        first = self.log.record(canonical(record).encode() + b"\n", **_VERIFY)
        self.assertEqual(first["outcome"], "archived")
        log = AcceptanceLog(self.log.path)
        self.assertEqual(log.get(_ID, **_ROUTE), record)
        self.assertIsNone(log.get("other", **_ROUTE))
        self.assertIsNone(log.ack("other", **_ROUTE))
        self.assertEqual(log.record(record, **_VERIFY), first | dict(outcome="duplicate"))
        ack = log.ack(_ID, **_ROUTE)
        self.assertEqual(
            ack, dict(**_ROUTE, request=_ID, format="premisewire/acceptance-ack/1", id=record["id"])
        )
        self.assertEqual(box.confirm(canonical(ack), request=_ID)["outcome"], "confirmed")
        self.assertEqual(box.confirm(ack, request=_ID)["outcome"], "duplicate")
        self.assertEqual(box.unconfirmed(), _EMPTY)
        self.assertEqual(box.acceptance(_ID), record)

    def test_unavailable_and_stale_never_queue_a_decision(self):
        self.box.register(**_PAIR, **_REGISTER)
        self.box.publish(_REVIEW, expected_revision=1, unavailable=["build"])
        for revision, expected in [(2, "blocked"), (3, "stale")]:
            self.assertIsNone(self.box.acceptance(_ID))
            result = self.box.deliver(self.reply, request=_ID, expected_revision=revision)
            self.assertEqual(result["outcome"], expected)
            self.assertIsNone(result["acceptance"])
            self.assertEqual(self.box.unconfirmed(), _EMPTY)
            self.assertEqual(self.box.status(_ID)["state"], "pending")
            if revision == 2:
                self.box.publish(_LATEST, expected_revision=2)
        with self.assertRaises(WireError):
            self.box.confirm({}, request=_ID)

    def test_later_unrelated_revision_is_the_accepted_snapshot(self):
        pair = _PAIR | dict(node="support")
        self.box.register(**pair, **_REGISTER)
        head = self.box.publish(_LATEST, expected_revision=1, unavailable=["release"])
        reply = issue_reply(**pair)
        with self.assertRaises(WireError):
            self.box.deliver(reply, request=_ID, expected_revision=1)
        self.assertIsNone(self.box.acceptance(_ID))
        result = self.box.deliver(reply, request=_ID)
        record = result["acceptance"]
        self.assertEqual(record["revision"], 2)
        self.assertEqual(record["snapshot"], head["snapshot"])
        trusted = dict(**pair, **_ROUTE, revision=2, accepted=_LATEST)
        with self.assertRaises(WireError):
            verify_acceptance(record, **trusted)
        self.assertEqual(
            verify_acceptance(record, **trusted, unavailable=["release"]), result["delivery"]
        )

    def test_recovery_after_publication_restores_identical_snapshot_at_later_revision(self):
        self.box.register(**_PAIR, **_REGISTER)
        self.box.publish(_REVIEW, expected_revision=1, unavailable=["build"])
        self.box.publish(_REVIEW, expected_revision=2)
        record = self.box.deliver(self.reply, request=_ID)["acceptance"]
        self.assertEqual(record["snapshot"], record["reply"]["reviewed_snapshot"])
        self.assertEqual(record["revision"], 3)
        with self.assertRaises(WireError):
            verify_acceptance(record, **_VERIFY)
        self.log.record(record, **(_VERIFY | dict(revision=3)))
        other = _rehash(record, revision=1)
        with self.assertRaises(WireError):
            self.log.record(other, **_VERIFY)
        self.assertEqual(self.log.get(_ID, **_ROUTE), record)

    def test_acceptance_route_is_pinned_and_cannot_be_replaced_by_a_live_notice(self):
        self.assertEqual(self.box.unconfirmed(), _EMPTY)
        for options in (
            dict(authority="builds"),
            dict(archive="desk"),
            dict(archive=True, authority="builds"),
            _REGISTER | dict(notify="desk"),
            _REGISTER | dict(receive="desk"),
            _REGISTER | dict(guard="inputs"),
            _REGISTER | dict(authority="A"),
            _REGISTER | dict(archive="a" * 49),
        ):
            with self.assertRaises(WireError):
                self.box.register(**_PAIR, **options)
        state = self.box.register(**_PAIR, **_REGISTER)
        self.assertEqual(self.box.register(**_PAIR, **_REGISTER), state)
        self.assertEqual(state["archive"], "desk")
        other = _PAIR | dict(request="replacement")
        for options in (
            {},
            dict(notify="desk"),
            _REGISTER | dict(archive="elsewhere"),
            _REGISTER | dict(authority="other"),
        ):
            with self.assertRaises(WireError):
                self.box.register(**other, **options, replaces=_ID)
        with self.assertRaises(WireError):
            self.box.register(**other, authority="other", archive="desk")
        self.box.register(**other, **_REGISTER, replaces=_ID)
        result = self.box.deliver(self.reply, request=_ID)
        self.assertEqual(result["outcome"], "superseded")
        self.assertIsNone(result["acceptance"])
        self.assertEqual(self.box.unconfirmed(), _EMPTY)

    def test_live_notices_and_archive_acks_are_not_interchangeable(self):
        record = self.decide()
        ack = self.log.record(record, **_VERIFY)["ack"]
        pair = _PAIR | dict(request="live")
        self.box.register(**pair, notify="desk")
        self.box.deliver(issue_reply(**pair), request="live")
        for key, func in [
            (_ID, self.box.prepare_notice),
            (_ID, self.box.notice_ack),
            ("live", self.box.acceptance),
        ]:
            with self.assertRaises(WireError):
                func(key)
        with self.assertRaises(WireError):
            self.box.acknowledge(ack, request="live")
        with self.assertRaises(WireError):
            self.box.confirm(ack, request="live")
        for bad in (
            record,
            ack | dict(format="premisewire/notice-ack/1"),
            ack | dict(request="live"),
            ack | dict(authority="other"),
            ack | dict(destination="other"),
            ack | dict(extra=None),
            canonical(ack) + "\r\n",
            b"\xff",
        ):
            with self.assertRaises(WireError):
                self.box.confirm(bad, request=_ID)
        self.assertEqual(len(self.box.unconfirmed()["requests"]), 1)
        self.assertEqual(len(self.box.outbox()["requests"]), 1)

    def test_rehashed_but_stale_blocked_or_substituted_inputs_are_rejected(self):
        record = self.decide()
        changed = _LATEST.replace("Test fixture repaired", "a different change")
        for doc, missing in ((_LATEST, []), (changed, []), (_REVIEW, ["build"])):
            pin = capture_network(doc, unavailable=missing)["fingerprint"]
            forged = _rehash(record, snapshot=pin, revision=2)
            with self.assertRaises(WireError):
                self.log.record(
                    forged, **(_VERIFY | dict(accepted=doc, unavailable=missing, revision=2))
                )
        for field, value in [
            ("revision", True),
            ("authority", "other"),
            ("destination", "other"),
            ("revision", 2),
            ("reply", self.reply | dict(request="other")),
            ("reply", self.reply | dict(status="unknown")),
        ]:
            with self.assertRaises(WireError):
                verify_acceptance(_rehash(record, **{field: value}), **_VERIFY)
        for value in [True, 0, -1, 1.0, "1", 2**53]:
            with self.assertRaises(WireError):
                verify_acceptance(record, **(_VERIFY | dict(revision=value)))
        self.assertFalse(self.log.path.exists())

    def test_only_canonical_packets_and_exact_review_inputs(self):
        record = self.decide()
        text = canonical(record)
        for bad in (
            " " + text,
            text + "\n\n",
            text + "\r\n",
            b"\xff",
            b" " * 2049,
            [],
            None,
            "{}",
            '{"authority":"builds",' + text[1:],
            json.dumps(record),
            record | dict(extra="x"),
            record | dict(revision=True),
            record | dict(reply=canonical(self.reply)),
            record | dict(reply=self.reply | dict(extra=1)),
            record | dict(id="0" * 64),
        ):
            with self.assertRaises(WireError):
                self.log.record(bad, **_VERIFY)
        for patch in (
            dict(request="other"),
            dict(node="release"),
            dict(reviewed_unavailable=["docs"]),
            dict(accepted=_BEFORE),
            dict(accepted=_REVIEW.replace("Run 29", "Run 22")),
        ):
            with self.assertRaises(WireError):
                self.log.record(text, **(_VERIFY | patch))
        self.assertFalse(self.log.path.exists())

    def test_archive_rejects_conflicting_records_even_when_both_verify_in_isolation(self):
        record = self.decide()
        self.log.record(record, **_VERIFY)
        with self.assertRaises(WireError):
            self.log.ack(_ID, authority="builds", destination="other")
        redirected = _rehash(record, destination="other")
        with self.assertRaises(WireError):
            self.log.record(redirected, **(_VERIFY | dict(destination="other")))
        # Different request, same authority revision, independently valid alternative history.
        alt = _REVIEW.replace("Run 29", "Run 22")
        pair = _PAIR | dict(request="other", reviewed=alt)
        reply = issue_reply(**pair)
        fork = _rehash(record, reply=reply, snapshot=reply["reviewed_snapshot"])
        trust = _VERIFY | pair | dict(accepted=alt)
        self.assertTrue(verify_acceptance(fork, **trust)["current"])
        with self.assertRaises(WireError):
            self.log.record(fork, **trust)
        independent = _rehash(fork, authority="elsewhere")
        self.log.record(independent, **(trust | dict(authority="elsewhere")))
        self.assertEqual(self.log.get(_ID, **_ROUTE), record)

    def test_archive_rejects_an_inbox_and_unrelated_database(self):
        record = self.decide()
        with self.assertRaises(WireError):
            AcceptanceLog(self.box.path).record(record, **_VERIFY)
        with closing(sqlite3.connect(self.log.path)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER)")
        with self.assertRaises(WireError):
            self.log.record(record, **_VERIFY)
        log = AcceptanceLog(self.root / "another")
        log.record(record, **_VERIFY)
        with self.assertRaises(WireError):
            ReplyInbox(log.path).publish(_REVIEW, expected_revision=0)
        self.assertEqual(log.get(_ID, **_ROUTE), record)

    def test_failed_queue_insert_rolls_back_the_authority_effect(self):
        self.box.register(**_PAIR, **_REGISTER)
        with closing(sqlite3.connect(self.box.path)) as db:
            db.execute("""CREATE TRIGGER fail_queue BEFORE INSERT ON archive_queue
                       BEGIN SELECT RAISE(ABORT,'storage failed'); END""")
        with self.assertRaisesRegex(WireError, "storage failed"):
            self.box.deliver(self.reply, request=_ID)
        self.assertEqual(self.box.status(_ID)["state"], "pending")
        self.assertIsNone(self.box.acceptance(_ID))
        self.assertEqual(self.box.unconfirmed(), _EMPTY)

    def test_archive_pagination_and_mixed_queues(self):
        for key in ["c", "a", "b", "d"]:
            pair = _PAIR | dict(request=key)
            self.box.register(**pair, **_REGISTER)
            self.box.deliver(issue_reply(**pair), request=key)
        page = self.box.unconfirmed(limit=2)
        self.assertEqual(page["next"], "b")
        self.assertEqual(page["requests"], [dict(request=k, **_ROUTE) for k in ("a", "b")])
        next_page = self.box.unconfirmed(after=page["next"], limit=2)
        self.assertIsNone(next_page["next"])
        self.assertEqual([r["request"] for r in next_page["requests"]], ["c", "d"])
        for invalid in (dict(limit=True), dict(limit=0), dict(after="A")):
            with self.assertRaises(WireError):
                self.box.unconfirmed(**invalid)

    def test_guard_before_or_after_authority_preserves_indexes_and_queues(self):
        for guard_first in (True, False):
            box = ReplyInbox(self.root / f"mixed-{guard_first}")
            box.publish(_REVIEW, expected_revision=0)
            desk = _PAIR | dict(request="received")
            if guard_first:
                box.register(**desk, receive="desk", guard="inputs", ordered=True)
            box.register(**_PAIR, **_REGISTER)
            if not guard_first:
                box.register(**desk, receive="desk", guard="inputs", ordered=True)
            box.deliver(self.reply, request=_ID)
            send = ReplyInbox(self.root / f"sender-{guard_first}")
            send.publish(_REVIEW, expected_revision=0)
            send.register(**desk, notify="desk")
            send.deliver(issue_reply(**desk), request="received")
            notice = send.prepare_notice("received")["notice"]
            checkpoint = issue_checkpoint(_LATEST, "qa", scope="inputs", epoch=2)
            result = box.receive_notice(notice, request="received", checkpoint=checkpoint)
            self.assertEqual(result["gate"]["state"], "behind")
            box.publish(_LATEST, expected_revision=1)
            retry = box.receive_notice(notice, request="received", checkpoint=checkpoint)
            self.assertEqual(retry["gate"]["state"], "ready")
            self.assertEqual(retry["outcome"], "stale")
            self.assertEqual(len(box.unconfirmed()["requests"]), 1)
            self.assertEqual(box.acceptance(_ID)["revision"], 1)
            with closing(sqlite3.connect(box.path)) as db:
                self.assertEqual(db.execute("PRAGMA application_id").fetchone()[0], 0x50574934)


class AcceptanceCommandsTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "builds.db"
        self.log = self.root / "archive.db"
        self.request = ["--request", _ID]
        self.route = [*self.request, "--authority", "builds", "--destination", "desk"]
        self.args = [
            *self.route,
            "--node",
            "qa",
            "--before",
            _A,
            "--reviewed",
            _B,
            "--accepted",
            _B,
            "--revision",
            "1",
        ]
        self.command("inbox", "publish", self.db, _B, "--expect-revision", "0")
        self.register = [
            "inbox",
            "register",
            self.db,
            _A,
            _B,
            "qa",
            *self.request,
            "--authority",
            "builds",
        ]

    def command(self, *args, data=b"", code=0, empty=False):
        result = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            input=data,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code == 2:
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
        else:
            self.assertFalse(result.stderr)
        if code == 2 or empty:
            self.assertFalse(result.stdout)
            return None
        value = json.loads(result.stdout)
        self.assertEqual(result.stdout, canonical(value).encode() + b"\n")
        return value

    def test_whole_flow_with_reopened_files_and_lost_response(self):
        self.command(*self.register, "--archive", "desk")
        read = ["inbox", "acceptance", self.db, *self.request]
        self.command(*read, code=1, empty=True)
        reply = canonical(issue_reply(**_PAIR)).encode()
        result = self.command("inbox", "deliver", self.db, "-", *self.request, data=reply)
        self.command("inbox", "publish", self.db, _C, "--expect-revision", "1")
        self.assertEqual(
            self.command("inbox", "unconfirmed", self.db)["requests"], [dict(request=_ID, **_ROUTE)]
        )
        packet = self.command(*read)
        self.assertEqual(packet, result["acceptance"])
        wire = canonical(packet).encode()
        checked = self.command("archive", "verify", "-", *self.args, data=wire)
        self.assertEqual(checked["at_acceptance"], result["delivery"])
        store = ["archive", "record", self.log, "-", *self.args]
        self.assertEqual(self.command(*store, data=wire)["outcome"], "archived")
        duplicate = self.command(*store, data=wire, code=1)
        self.assertEqual(duplicate["outcome"], "duplicate")
        self.assertEqual(self.command("archive", "get", self.log, *self.route), packet)
        self.command(
            "archive", "get", self.log, *self.route, "--request", "absent", code=1, empty=True
        )
        ack = self.command("archive", "ack", self.log, *self.route)
        self.assertEqual(duplicate["ack"], ack)
        confirm = ["inbox", "confirm", self.db, "-", *self.request]
        for outcome in ("confirmed", "duplicate"):
            self.assertEqual(
                self.command(*confirm, data=canonical(ack).encode())["outcome"], outcome
            )
        self.assertEqual(self.command("inbox", "unconfirmed", self.db), _EMPTY)
        self.assertEqual(self.command(*read), packet)

    def test_reject_missing_routes_bad_wire_and_wrong_acceptance_pin(self):
        self.command(*self.register, code=2)
        self.command(*self.register, "--archive", "desk", "--notify", "desk", code=2)
        self.command(*self.register, "--archive", "desk")
        record = ReplyInbox(self.db).deliver(issue_reply(**_PAIR), request=_ID)["acceptance"]
        store = ["archive", "record", self.log, "-", *self.args]
        for data in (b"\xff", b"x" * 2049, canonical(record).encode() + b"\n\n"):
            self.command(*store, data=data, code=2)
        for field, value in (
            ("--accepted", _C),
            ("--revision", "2"),
            ("--before", "-"),
            ("--authority", "wrong"),
            ("--unavailable", "build"),
        ):
            self.command(*store, field, value, data=canonical(record).encode(), code=2)
        self.assertFalse(self.log.exists())
