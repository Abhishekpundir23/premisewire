"""A sender's outbox and a cooperating destination share only canonical messages."""

import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, WireError, canonical, issue_reply, verify_reply

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{name}.pwn" for name in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (p.read_text(encoding="utf-8") for p in (_A, _B, _C))
_KEY = "case-29"
_PAIR = dict(before=_BEFORE, reviewed=_REVIEWED, node="release", request=_KEY)
_REPLY = issue_reply(**_PAIR)
_ID = "2775ba983b3869ec35cc952472148b1a6e86310e327a33e961c01c2f96263a3c"
_NOTICE = dict(
    format="premisewire/notice/1",
    id=_ID,
    node="release",
    action="withdraw",
    request=_KEY,
    destination="desk",
    receipt=_REPLY["reviewed_receipt"],
)
_ACK = dict(format="premisewire/notice-ack/1", id=_ID, request=_KEY, destination="desk")
_EMPTY = {"requests": [], "next": None}


def invalid_packets(packet):
    wire = canonical(packet)
    for k in packet:
        yield packet | {k: packet[k] + "x"}
        yield packet | {k: 1}
        yield {field: value for field, value in packet.items() if field != k}
    yield from (
        packet | {"extra": ""},
        b"\xff",
        b" " * 1025,
        None,
        False,
        [],
        '{"id":"extra",' + wire[1:],
        wire + "\r\n",
        "\ufeff" + wire,
        " " + wire,
        wire + "\n\n",
        json.dumps(packet),
    )


class HandoffTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sender = ReplyInbox(self.root / "sender.db")
        self.receiver = ReplyInbox(self.root / "receiver.db")
        for db in (self.sender, self.receiver):
            db.publish(_REVIEWED, expected_revision=0)

    def queue(self):
        self.sender.register(**_PAIR, notify="desk")
        self.assertEqual(self.sender.outbox(), _EMPTY)
        self.assertEqual(self.sender.deliver(_REPLY, request=_KEY)["outcome"], "recorded")
        self.assertEqual(
            self.sender.outbox(), dict(requests=[dict(request=_KEY, destination="desk")], next=None)
        )
        return self.sender.prepare_notice(_KEY)["notice"]

    def test_stable_wire_and_historical_acknowledgement(self):
        self.receiver.register(**_PAIR, receive="desk")
        self.assertIsNone(self.receiver.notice_ack(_KEY))
        self.assertEqual(self.queue(), _NOTICE)
        self.assertEqual(self.sender.prepare_notice(_KEY)["notice"], _NOTICE)
        result = self.receiver.receive_notice(canonical(_NOTICE) + "\n", request=_KEY)
        self.assertEqual(result["ack"], _ACK)
        self.assertEqual(result["outcome"], "recorded")
        self.assertEqual(result["delivery"], verify_reply(_REPLY, **_PAIR, latest=_REVIEWED))
        self.assertEqual(self.receiver.outbox(), _EMPTY)
        self.assertEqual(self.receiver.notice_ack(_KEY), _ACK)
        self.assertEqual(
            self.sender.acknowledge((canonical(_ACK) + "\n").encode(), request=_KEY)["outcome"],
            "acknowledged",
        )
        self.assertEqual(self.sender.acknowledge(_ACK, request=_KEY)["outcome"], "duplicate")
        self.assertEqual(self.sender.deliver(_REPLY, request=_KEY)["outcome"], "duplicate")
        self.assertEqual(self.sender.outbox(), _EMPTY)
        after = self.sender.prepare_notice(_KEY)
        self.assertIsNone(after["notice"])
        self.assertEqual(after["state"], "acknowledged")

    def test_only_checked_completed_sender_may_prepare_or_confirm(self):
        self.sender.register(**_PAIR, notify="desk")
        for call in (
            lambda: self.sender.prepare_notice(_KEY),
            lambda: self.sender.acknowledge(_ACK, request=_KEY),
        ):
            with self.assertRaises(WireError):
                call()
        self.sender.publish(_LATEST, expected_revision=1)
        self.assertEqual(self.sender.deliver(_REPLY, request=_KEY)["outcome"], "stale")
        self.assertEqual(self.sender.outbox(), _EMPTY)
        self.sender.register(
            **(_PAIR | dict(reviewed=_LATEST, request="next")), notify="desk", replaces=_KEY
        )
        with self.assertRaises(WireError):
            self.sender.prepare_notice(_KEY)
        self.assertEqual(self.sender.deliver(_REPLY, request=_KEY)["outcome"], "superseded")
        self.assertEqual(self.sender.outbox(), _EMPTY)

    def test_transport_requires_exact_bytes_before_and_after_completion(self):
        self.queue()
        self.receiver.register(**_PAIR, receive="desk")
        for attempt in range(2):
            for bad in invalid_packets(_NOTICE):
                with self.assertRaises(WireError):
                    self.receiver.receive_notice(bad, request=_KEY)
            for bad in invalid_packets(_ACK):
                with self.assertRaises(WireError):
                    self.sender.acknowledge(bad, request=_KEY)
            response = self.receiver.receive_notice(canonical(_NOTICE).encode(), request=_KEY)
            self.assertEqual(response["outcome"], ("recorded", "duplicate")[attempt])
            self.assertEqual(
                self.sender.acknowledge(response["ack"], request=_KEY)["outcome"],
                ("acknowledged", "duplicate")[attempt],
            )

    def test_receiver_preselects_destination_request_target_and_full_review(self):
        packet = self.queue()
        for i, changes in enumerate(
            (
                dict(receive="remote"),
                dict(request="other"),
                dict(node="qa"),
                dict(
                    before=_BEFORE.replace('editor:1 + guide.ready "Migration guide reviewed"', "")
                ),
                dict(reviewed=_LATEST),
                dict(unavailable=["support"]),
            )
        ):
            recipient = ReplyInbox(self.root / f"to{i}")
            params = (_PAIR | {"receive": "desk"}) | changes
            recipient.publish(
                params["reviewed"], expected_revision=0, unavailable=params.get("unavailable", ())
            )
            recipient.register(**params)
            with self.assertRaises(WireError):
                recipient.receive_notice(packet, request=params["request"])
            self.assertIsNone(recipient.notice_ack(params["request"]))

    def test_local_delivery_cannot_bypass_received_notice_or_manufacture_an_ack(self):
        self.receiver.register(**_PAIR, receive="desk")
        self.sender.register(**_PAIR)
        self.sender.deliver(_REPLY, request=_KEY)
        for operation in (
            lambda: self.receiver.deliver(_REPLY, request=_KEY),
            lambda: self.sender.notice_ack(_KEY),
            lambda: self.sender.receive_notice(_NOTICE, request=_KEY),
            lambda: self.receiver.acknowledge(_ACK, request=_KEY),
            lambda: self.sender.prepare_notice(_KEY),
            lambda: self.receiver.prepare_notice(_KEY),
        ):
            with self.assertRaises(WireError):
                operation()
        self.assertIsNone(self.receiver.notice_ack(_KEY))
        self.assertEqual(self.sender.outbox(), _EMPTY)

    def test_notification_role_survives_registration_retries_and_replacements(self):
        for options in (
            dict(notify="a", receive="b"),
            dict(receive="Desk"),
            dict(notify=""),
            dict(receive=True),
            dict(notify="x" * 49),
        ):
            with self.assertRaises(WireError):
                self.receiver.register(**_PAIR, **options)
        old = self.receiver.register(**_PAIR, receive="desk")
        self.assertEqual(old["receive"], "desk")
        self.assertEqual(self.receiver.register(**_PAIR, receive="desk"), old)
        replacement = _PAIR | dict(request="again", replaces=_KEY)
        for changed in ({}, dict(receive="another"), dict(notify="desk")):
            for pair in (_PAIR, replacement):
                with self.assertRaises(WireError):
                    self.receiver.register(**pair, **changed)
            self.assertEqual(self.receiver.status(_KEY), old)
        self.receiver.register(**replacement, receive="desk")
        result = self.receiver.receive_notice(_NOTICE, request=_KEY)
        self.assertEqual(result["outcome"], "superseded")
        self.assertIsNone(result["ack"])
        self.assertIsNone(self.receiver.notice_ack(_KEY))

    def test_recheck_on_both_sides_while_queued_and_while_in_flight(self):
        notice = self.queue()
        self.receiver.register(**_PAIR, receive="desk")
        for db in (self.sender, self.receiver):
            db.publish(_REVIEWED, expected_revision=1, unavailable=["build"])
        held = self.sender.prepare_notice(_KEY)
        self.assertEqual(held["state"], "blocked")
        self.assertIsNone(held["notice"])
        arrival = self.receiver.receive_notice(notice, request=_KEY)
        self.assertEqual(arrival["outcome"], "blocked")
        self.assertIsNone(arrival["ack"])
        for db in (self.sender, self.receiver):
            db.publish(_REVIEWED, expected_revision=2, unavailable=["support"])
        self.assertEqual(self.sender.prepare_notice(_KEY)["notice"], notice)
        with self.assertRaises(WireError):
            self.receiver.receive_notice(notice, request=_KEY, expected_revision=1)
        self.receiver.publish(_LATEST, expected_revision=3)
        arrival = self.receiver.receive_notice(notice, request=_KEY, expected_revision=4)
        self.assertEqual(arrival["outcome"], "stale")
        self.assertIsNone(arrival["ack"])
        self.sender.publish(_LATEST, expected_revision=3)
        held = self.sender.prepare_notice(_KEY)
        self.assertEqual(held["state"], "stale")
        self.assertIsNone(held["notice"])
        self.assertIsNone(self.receiver.notice_ack(_KEY))
        self.assertEqual(len(self.sender.outbox()["requests"]), 1)

    def test_duplicate_after_correction_retains_ack_and_new_evidence_is_stale(self):
        notice = self.queue()
        self.receiver.register(**_PAIR, receive="desk")
        saved = self.receiver.receive_notice(notice, request=_KEY)
        for db in (self.sender, self.receiver):
            db.publish(_LATEST, expected_revision=1)
        duplicate = self.receiver.receive_notice(notice, request=_KEY)
        self.assertEqual(duplicate["delivery"]["state"], "stale")
        self.assertEqual(duplicate["completion"], saved["completion"])
        self.assertEqual(duplicate["ack"], saved["ack"])
        self.sender.acknowledge(self.receiver.notice_ack(_KEY), request=_KEY)
        check = self.sender.prepare_notice(_KEY)
        self.assertEqual(check["state"], "acknowledged")
        self.assertEqual(check["delivery"]["state"], "stale")

    def test_no_cross_request_ack_and_bounded_recovery_pages(self):
        for key in ("c", "a", "b"):
            pair = _PAIR | dict(request=key)
            self.sender.register(**pair, notify="desk")
            self.receiver.register(**pair, receive="desk")
            self.sender.deliver(issue_reply(**pair), request=key)
        page = self.sender.outbox(limit=2)
        self.assertEqual([row["request"] for row in page["requests"]], ["a", "b"])
        self.assertEqual(page["next"], "b")
        last = self.sender.outbox(limit=2, after=page["next"])
        self.assertEqual(last, dict(requests=[dict(request="c", destination="desk")], next=None))
        for bad in (dict(after=""), dict(limit=False), dict(limit=1001)):
            with self.assertRaises(WireError):
                self.sender.outbox(**bad)
        ack = self.receiver.receive_notice(self.sender.prepare_notice("a")["notice"], request="a")[
            "ack"
        ]
        with self.assertRaises(WireError):
            self.sender.acknowledge(ack, request="b")
        self.sender.acknowledge(ack, request="a")
        self.assertEqual(self.sender.outbox(limit=1)["requests"][0]["request"], "b")

    def test_routing_upgrade_is_atomic_and_keeps_existing_rows(self):
        def inspect():
            with closing(sqlite3.connect(self.sender.path)) as db:
                version = db.execute("PRAGMA application_id").fetchone()[0]
                tables = {
                    row[0]
                    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                return version, tables

        self.sender.register(**_PAIR)
        result = self.sender.deliver(_REPLY, request=_KEY)
        prior = inspect()
        self.assertEqual(prior, (0x50574931, {"checkpoint", "requests"}))
        other = _PAIR | dict(request="another")
        with self.assertRaises(WireError):
            self.sender.register(**other, notify="desk", replaces=_KEY)
        self.assertEqual(inspect(), prior)
        self.sender.register(**other, notify="desk")
        self.assertEqual(inspect(), (0x50574932, {"checkpoint", "requests", "outbox"}))
        self.assertEqual(self.sender.status(_KEY)["completion"], result["completion"])
        self.assertEqual(self.sender.outbox(), _EMPTY)

    def test_completion_rolls_back_when_its_outbox_insert_fails(self):
        self.sender.register(**_PAIR, notify="desk")
        with closing(sqlite3.connect(self.sender.path)) as db:
            db.execute("""CREATE TRIGGER refuse_queue BEFORE INSERT ON outbox
                      BEGIN SELECT RAISE(ABORT, 'failed insert'); END""")
        with self.assertRaisesRegex(WireError, "failed insert"):
            self.sender.deliver(_REPLY, request=_KEY)
        self.assertEqual(self.sender.status(_KEY)["state"], "pending")
        self.assertEqual(self.sender.outbox(), _EMPTY)

    def test_terminal_messages_are_not_interchangeable(self):
        old = self.queue()
        self.receiver.register(**_PAIR, receive="desk")
        self.assertIsNone(self.receiver.notice_retirement(_KEY))
        self.receiver.register(**(_PAIR | {"request": "next"}), replaces=_KEY, receive="desk")
        retirement = self.receiver.notice_retirement(_KEY)
        self.assertIsNone(self.receiver.notice_ack(_KEY))
        self.assertEqual(retirement, _ACK | dict(format="premisewire/notice-retired/1"))
        self.assertEqual(self.receiver.receive_notice(old, request=_KEY)["retirement"], retirement)
        with self.assertRaises(WireError):
            self.sender.acknowledge(retirement, request=_KEY)
        with self.assertRaises(WireError):
            self.sender.retire_notice(_ACK, request=_KEY)
        for invalid in invalid_packets(retirement):
            with self.assertRaises(WireError):
                self.sender.retire_notice(invalid, request=_KEY)
        self.assertEqual(self.sender.prepare_notice(_KEY)["state"], "ready")
        self.sender.publish(_LATEST, expected_revision=1)
        for outcome in ("retired", "duplicate"):
            result = self.sender.retire_notice(canonical(retirement).encode(), request=_KEY)
            self.assertEqual(result["outcome"], outcome)
        self.assertEqual(self.sender.outbox(), _EMPTY)
        self.assertEqual(self.sender.prepare_notice(_KEY)["state"], "retired")
        self.assertIsNone(self.sender.prepare_notice(_KEY)["notice"])
        with self.assertRaisesRegex(WireError, "conflicting"):
            self.sender.acknowledge(_ACK, request=_KEY)
        self.assertEqual(self.sender.status(_KEY)["state"], "completed")

    def test_completed_notice_cannot_be_retired(self):
        self.queue()
        self.sender.acknowledge(_ACK, request=_KEY)
        with self.assertRaisesRegex(WireError, "conflicting"):
            self.sender.retire_notice(
                _ACK | dict(format="premisewire/notice-retired/1"), request=_KEY
            )
        self.assertEqual(self.sender.prepare_notice(_KEY)["state"], "acknowledged")


class HandoffCliTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sender = Path(folder.name) / "from.db"
        self.receiver = Path(folder.name) / "to.db"
        for db, role in ((self.sender, "--notify"), (self.receiver, "--receive")):
            self.command("publish", db, _B, "--expect-revision", "0")
            self.command("register", db, _A, _B, "release", role, "desk", "--request", _KEY)
        self.command(
            "deliver", self.sender, "-", "--request", _KEY, data=canonical(_REPLY).encode()
        )

    def command(self, op, path, *args, data=b"", expected=0):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", "inbox", op, path, *args],
            input=data,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, expected, run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)
        if expected == 2:
            self.assertTrue(run.stderr)
            self.assertFalse(run.stdout)
        elif run.stdout:
            self.assertEqual(run.stdout, canonical(json.loads(run.stdout)).encode() + b"\n")
            self.assertFalse(run.stderr)
        return run.stdout

    def test_read_only_recovery_without_retransmission(self):
        key = ["--request", _KEY]
        self.assertEqual(self.command("notice-ack", self.receiver, *key, expected=1), b"")
        notice = self.command("prepare-notice", self.sender, *key, "--wire")
        self.assertEqual(json.loads(notice), _NOTICE)
        self.command(
            "receive-notice",
            self.receiver,
            "-",
            *key,
            "--expect-revision",
            "2",
            data=notice,
            expected=2,
        )
        result = self.command("receive-notice", self.receiver, "-", *key, data=notice)
        self.assertEqual(json.loads(result)["outcome"], "recorded")
        self.command("publish", self.sender, _C, "--expect-revision", "1")
        self.assertEqual(
            self.command("prepare-notice", self.sender, *key, "--wire", expected=1), b""
        )
        check = json.loads(self.command("prepare-notice", self.sender, *key, expected=1))
        self.assertEqual(check["state"], "stale")
        self.assertIsNone(check["notice"])
        ack = self.command("notice-ack", self.receiver, *key)
        self.assertEqual(json.loads(ack), _ACK)
        for outcome in ("acknowledged", "duplicate"):
            result = self.command("acknowledge", self.sender, "-", *key, data=ack)
            self.assertEqual(json.loads(result)["outcome"], outcome)
        self.assertEqual(json.loads(self.command("outbox", self.sender)), _EMPTY)

    def test_failed_and_duplicate_receipts_have_distinct_exit_codes(self):
        key = ["--request", _KEY]
        self.command(
            "register",
            self.sender,
            _A,
            _B,
            "qa",
            "--notify",
            "desk",
            "--receive",
            "desk",
            *key,
            expected=2,
        )
        notice = self.command("prepare-notice", self.sender, *key, "--wire")
        for invalid in (b"x" * 1025, b"\xff", b"{}"):
            self.command("receive-notice", self.receiver, "-", *key, data=invalid, expected=2)
            self.command("acknowledge", self.sender, "-", *key, data=invalid, expected=2)
        for code, outcome in ((0, "recorded"), (1, "duplicate")):
            result = self.command(
                "receive-notice", self.receiver, "-", *key, data=notice, expected=code
            )
            self.assertEqual(json.loads(result)["outcome"], outcome)
        self.assertEqual(
            json.loads(self.command("outbox", self.sender, "--limit", "1"))["requests"][0][
                "request"
            ],
            _KEY,
        )

    def test_receiver_retirement_recovered_by_id(self):
        key = ["--request", _KEY]
        self.assertEqual(self.command("notice-retirement", self.receiver, *key, expected=1), b"")
        self.command(
            "register",
            self.receiver,
            _A,
            _B,
            "release",
            "--request",
            "new",
            "--receive",
            "desk",
            "--replaces",
            _KEY,
        )
        retired = self.command("notice-retirement", self.receiver, *key)
        self.command("acknowledge", self.sender, "-", *key, data=retired, expected=2)
        done = self.command("retire-notice", self.sender, "-", *key, data=retired)
        self.assertEqual(json.loads(done)["outcome"], "retired")
        self.assertEqual(json.loads(self.command("outbox", self.sender)), _EMPTY)
