"""Interrupt a handoff across two stores and race independent recipient processes."""

import multiprocessing
import os
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, WireError, canonical, issue_reply

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_REQUEST = "review-1"
_REPLY = canonical(issue_reply(_BEFORE, _REVIEWED, "qa", request=_REQUEST)).encode()
_SPAWN = multiprocessing.get_context("spawn")


def _worker(path, operation, wire, *, crash=None, barrier=None, result=None):
    inbox = ReplyInbox(path)
    transaction = inbox._transaction

    @contextmanager
    def boundary(*, write=False, **kwargs):
        if write and barrier is not None:
            barrier.wait(timeout=15)
        with transaction(write=write, **kwargs) as db:
            yield db
            if write and crash:
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected an uncommitted change")
                if crash == "before":
                    os._exit(71)
        if write and crash == "after":
            os._exit(72)

    inbox._transaction = boundary
    if operation == "publish":
        response = inbox.publish(_LATEST, expected_revision=1)
    elif operation == "replace":
        try:
            response = inbox.register(
                _BEFORE, _REVIEWED, "qa", request="replacement", receive="desk", replaces=_REQUEST
            )
        except WireError as exc:
            response = {"error": str(exc)}
    else:
        response = getattr(inbox, operation)(wire, request=_REQUEST)
    if result is not None:
        result.send(response)


class HandoffProcessTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.sender = Path(temp.name) / "sender.db"
        self.receiver = Path(temp.name) / "receiver.db"
        for path, role in ((self.sender, "notify"), (self.receiver, "receive")):
            box = ReplyInbox(path)
            box.publish(_REVIEWED, expected_revision=0)
            box.register(_BEFORE, _REVIEWED, "qa", request=_REQUEST, **{role: "desk"})
        # Count durable writes at the actual recipient checkpoint, including
        # rewrites that would be invisible when reading the final row alone.
        with closing(sqlite3.connect(self.receiver)) as db:
            db.executescript("""
                CREATE TABLE effects(revision INTEGER);
                CREATE TRIGGER observe_effect AFTER UPDATE OF completion ON requests
                WHEN NEW.completion IS NOT NULL
                BEGIN
                    INSERT INTO effects SELECT revision FROM checkpoint;
                END;
            """)

    def start(self, path, operation, wire, **kwargs):
        process = _SPAWN.Process(target=_worker, args=(path, operation, wire), kwargs=kwargs)
        process.start()

        def cleanup():
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()

        self.addCleanup(cleanup)
        return process

    def interrupt(self, path, operation, wire, stage):
        process = self.start(path, operation, wire, crash=stage)
        process.join(timeout=15)
        self.assertEqual(process.exitcode, 71 if stage == "before" else 72)

    def race(self, path, wire, *operations):
        barrier = _SPAWN.Barrier(len(operations))
        workers = []
        for operation in operations:
            reader, writer = _SPAWN.Pipe(duplex=False)
            self.addCleanup(reader.close)
            with writer:
                process = self.start(path, operation, wire, barrier=barrier, result=writer)
            workers.append((process, reader))
        results = []
        for process, reader in workers:
            self.assertTrue(reader.poll(25), "worker did not respond")
            results.append(reader.recv())
            process.join(timeout=5)
            self.assertEqual(process.exitcode, 0)
        return results

    def check_effects(self, revisions):
        with closing(sqlite3.connect(self.receiver)) as db:
            self.assertEqual([r for (r,) in db.execute("SELECT revision FROM effects")], revisions)

    def check_outbox(self, waiting):
        items = ReplyInbox(self.sender).outbox()
        expected = [(_REQUEST, "desk")] if waiting else []
        self.assertEqual([(r["request"], r["destination"]) for r in items["requests"]], expected)
        self.assertIsNone(items["next"])

    def ready(self):
        prepared = ReplyInbox(self.sender).prepare_notice(_REQUEST)
        self.assertEqual(prepared["state"], "ready")
        return canonical(prepared["notice"]).encode()

    def test_recover_each_lost_response_even_if_the_evidence_later_changes(self):
        self.interrupt(self.sender, "deliver", _REPLY, "before")
        self.assertEqual(ReplyInbox(self.sender).status(_REQUEST)["state"], "pending")
        self.check_outbox(False)
        self.interrupt(self.sender, "deliver", _REPLY, "after")
        self.assertEqual(ReplyInbox(self.sender).status(_REQUEST)["state"], "completed")
        self.check_outbox(True)

        wire = self.ready()
        self.interrupt(self.receiver, "receive_notice", wire, "before")
        self.assertIsNone(ReplyInbox(self.receiver).notice_ack(_REQUEST))
        self.check_effects([])
        self.assertEqual(self.ready(), wire)
        self.interrupt(self.receiver, "receive_notice", wire, "after")
        self.check_effects([1])
        self.check_outbox(True)

        # Recover the prior receipt without sending the superseded notice.
        for path in (self.sender, self.receiver):
            ReplyInbox(path).publish(_LATEST, expected_revision=1)
        held = ReplyInbox(self.sender).prepare_notice(_REQUEST)
        self.assertEqual(held["state"], "stale")
        self.assertIsNone(held["notice"])
        ack = ReplyInbox(self.receiver).notice_ack(_REQUEST)
        self.assertIsInstance(ack, dict)
        proof = canonical(ack).encode()
        self.interrupt(self.sender, "acknowledge", proof, "before")
        self.check_outbox(True)
        self.interrupt(self.sender, "acknowledge", proof, "after")
        self.check_outbox(False)
        sender = ReplyInbox(self.sender)
        self.assertEqual(sender.acknowledge(proof, request=_REQUEST)["outcome"], "duplicate")
        self.assertEqual(sender.prepare_notice(_REQUEST)["state"], "acknowledged")
        self.check_effects([1])

    def test_two_recipients_then_two_acknowledgements(self):
        ReplyInbox(self.sender).deliver(_REPLY, request=_REQUEST)
        a, b = self.race(self.receiver, self.ready(), "receive_notice", "receive_notice")
        self.assertCountEqual([a["outcome"], b["outcome"]], ["recorded", "duplicate"])
        self.assertEqual(a["completion"], b["completion"])
        self.assertEqual(a["ack"], b["ack"])
        self.assertEqual(a["ack"], ReplyInbox(self.receiver).notice_ack(_REQUEST))
        self.check_outbox(True)
        proof = canonical(a["ack"]).encode()
        x, y = self.race(self.sender, proof, "acknowledge", "acknowledge")
        self.assertCountEqual([x["outcome"], y["outcome"]], ["acknowledged", "duplicate"])
        self.check_outbox(False)
        self.check_effects([1])

    def test_in_flight_notice_races_replacement_at_the_recipient(self):
        sender = ReplyInbox(self.sender)
        sender.deliver(_REPLY, request=_REQUEST)
        result, replacement = self.race(self.receiver, self.ready(), "receive_notice", "replace")
        receiver = ReplyInbox(self.receiver)
        ack = receiver.notice_ack(_REQUEST)
        retirement = receiver.notice_retirement(_REQUEST)
        self.assertEqual(result["ack"], ack)
        self.check_outbox(True)
        if result["outcome"] == "recorded":
            self.assertIn("pending", replacement["error"])
            with self.assertRaisesRegex(WireError, "unknown request"):
                receiver.status("replacement")
            self.assertIsNone(retirement)
            self.assertIsNone(result.get("retirement"))
            self.assertIsInstance(ack, dict)
            confirmed = sender.acknowledge(canonical(ack).encode(), request=_REQUEST)
            self.assertEqual(confirmed["outcome"], "acknowledged")
            self.assertEqual(sender.prepare_notice(_REQUEST)["state"], "acknowledged")
            self.check_effects([1])
        else:
            self.assertEqual(result["outcome"], "superseded")
            self.assertEqual(result["superseded_by"], "replacement")
            self.assertEqual(replacement, receiver.status("replacement"))
            self.assertEqual(replacement["state"], "pending")
            self.assertIsNone(ack)
            self.assertIsInstance(retirement, dict)
            self.assertEqual(result["retirement"], retirement)
            retired = sender.retire_notice(canonical(retirement).encode(), request=_REQUEST)
            self.assertEqual(retired["outcome"], "retired")
            self.assertEqual(sender.prepare_notice(_REQUEST)["state"], "retired")
            self.check_effects([])
        self.check_outbox(False)

    def test_in_flight_notice_races_a_correction_at_the_recipient(self):
        ReplyInbox(self.sender).deliver(_REPLY, request=_REQUEST)
        result, head = self.race(self.receiver, self.ready(), "receive_notice", "publish")
        receiver = ReplyInbox(self.receiver)
        self.assertEqual(head, receiver.checkpoint())
        self.assertEqual(head["revision"], 2)
        self.assertEqual(result["ack"], receiver.notice_ack(_REQUEST))
        if result["revision"] == 1:
            self.assertEqual(result["outcome"], "recorded")
            self.assertIsInstance(result["ack"], dict)
            self.check_effects([1])
        else:
            self.assertEqual(result["revision"], 2)
            self.assertEqual(result["outcome"], "stale")
            self.assertIsNone(result["ack"])
            self.assertEqual(receiver.status(_REQUEST)["state"], "pending")
            self.check_effects([])
        self.check_outbox(True)
