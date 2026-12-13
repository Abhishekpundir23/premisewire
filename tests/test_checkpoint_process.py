"""Check that a recipient's gate, writer prefixes and completion share a transaction."""

import hashlib
import multiprocessing
import os
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, WireError, canonical, issue_checkpoint, issue_reply

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _REVIEWED, _CORRECTED = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
# Two extra entries in a relevant writer's log leave the active QA facts untouched.
_MINIMUM = _REVIEWED.replace("node qa", 'ci:4 + notes "First note"\nnode qa')
_AHEAD = _MINIMUM.replace("node qa", 'ci:5 + notes "Later note"\nnode qa')
_FORK = _MINIMUM.replace("First note", "Different note")
_ID = "review-29"
_REVIEW = dict(before=_BEFORE, reviewed=_REVIEWED, node="qa", request=_ID)
_REGISTER = dict(**_REVIEW, receive="desk", guard="dependencies")
_SPAWN = multiprocessing.get_context("spawn")


def _pin(source):
    return issue_checkpoint(source, "qa", scope="dependencies")


def _worker(path, method, kwargs, *, crash=None, barrier=None, pipe=None):
    inbox = ReplyInbox(path)
    transaction = inbox._transaction

    @contextmanager
    def boundary(*, write=False, **options):
        if write and barrier is not None:
            barrier.wait(timeout=15)
        with transaction(write=write, **options) as db:
            yield db
            if write and crash:
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected an uncommitted change")
                if crash == "before":
                    os._exit(71)
        if write and crash == "after":
            os._exit(72)

    inbox._transaction = boundary
    result = getattr(inbox, method)(**kwargs)
    if pipe is not None:
        pipe.send(result)


class CheckpointProcessTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "recipient.db"
        ReplyInbox(self.path).publish(_REVIEWED, expected_revision=0)
        self.sender = ReplyInbox(Path(temp.name) / "sender.db")
        self.sender.publish(_REVIEWED, expected_revision=0)
        self.sender.register(**_REVIEW, notify="desk")
        self.sender.deliver(issue_reply(**_REVIEW), request=_ID)
        self.notice = canonical(self.sender.prepare_notice(_ID)["notice"]).encode()

    def start(self, method, kwargs, **options):
        worker = _SPAWN.Process(target=_worker, args=(self.path, method, kwargs), kwargs=options)
        worker.start()

        def cleanup():
            if worker.is_alive():
                worker.kill()
            worker.join(timeout=5)
            worker.close()

        self.addCleanup(cleanup)
        return worker

    def interrupt(self, method, kwargs, stage):
        worker = self.start(method, kwargs, crash=stage)
        worker.join(timeout=20)
        self.assertEqual(worker.exitcode, 71 if stage == "before" else 72)

    def receive(self, checkpoint):
        return ReplyInbox(self.path).receive_notice(self.notice, request=_ID, checkpoint=checkpoint)

    def assert_held(self, result, state):
        self.assertEqual(result["outcome"], "held")
        self.assertEqual(result["gate"]["state"], state)
        self.assertIsNone(result["ack"])
        self.assertIsNone(result["completion"])

    def test_guard_registration_and_database_upgrade_commit_together(self):
        old = ReplyInbox(self.path)
        standard = _REVIEW | {"request": "ordinary"}
        ordinary = old.register(**standard, receive="desk")

        def version():
            with closing(sqlite3.connect(self.path)) as db:
                return db.execute("PRAGMA application_id").fetchone()[0].to_bytes(4, "big")

        self.assertEqual(version(), b"PWI2")
        self.interrupt("register", _REGISTER, "before")
        self.assertEqual(version(), b"PWI2")
        with self.assertRaises(WireError):
            ReplyInbox(self.path).status(_ID)
        self.interrupt("register", _REGISTER, "after")
        self.assertEqual(version(), b"PWI3")
        reopened = ReplyInbox(self.path)
        self.assertEqual(reopened.status("ordinary"), ordinary)
        with self.assertRaises(WireError):
            reopened.receive_notice(self.notice, request=_ID)
        self.assertEqual(reopened.status(_ID)["state"], "pending")
        self.assertEqual(self.receive(_pin(_REVIEWED))["outcome"], "recorded")

        # Existing unguarded routes continue to work in the upgraded store.
        self.sender.register(**standard, notify="desk")
        self.sender.deliver(issue_reply(**standard), request="ordinary")
        notice = self.sender.prepare_notice("ordinary")["notice"]
        result = reopened.receive_notice(notice, request="ordinary")
        self.assertEqual(result["outcome"], "recorded")
        self.assertNotIn("gate", result)
        self.assertNotIn("checkpoint", result["completion"])
        self.assertEqual(reopened.notice_ack("ordinary"), result["ack"])

    def test_prefixes_survive_restart_and_lost_ack_can_be_recovered_while_blocked(self):
        ReplyInbox(self.path).register(**_REGISTER)
        publication = dict(source=_AHEAD, expected_revision=1)
        pin = canonical(_pin(_MINIMUM)).encode()
        self.interrupt("publish", publication, "before")
        self.assertEqual(ReplyInbox(self.path).checkpoint()["revision"], 1)
        self.assert_held(self.receive(pin), "behind")
        self.interrupt("publish", publication, "after")
        self.assertEqual(ReplyInbox(self.path).checkpoint()["revision"], 2)
        self.assert_held(self.receive(_pin(_FORK)), "fork")

        # Only a saved intermediate prefix distinguishes the two shorter pins.
        receive = dict(notice=self.notice, request=_ID, checkpoint=pin)
        self.interrupt("receive_notice", receive, "before")
        self.assertIsNone(ReplyInbox(self.path).notice_ack(_ID))
        self.interrupt("receive_notice", receive, "after")
        box = ReplyInbox(self.path)
        ack = box.notice_ack(_ID)
        self.assertIsInstance(ack, dict)
        saved = box.status(_ID)["completion"]
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["checkpoint"], hashlib.sha256(pin).hexdigest())

        box.publish(_AHEAD, expected_revision=2, unavailable=["build"])
        retry = self.receive(_pin(_AHEAD))
        self.assertEqual(retry["outcome"], "duplicate")
        self.assertEqual(retry["delivery"]["state"], "blocked")
        self.assertEqual(retry["gate"]["state"], "unavailable")
        self.assertEqual(retry["completion"], saved)
        self.assertEqual(retry["ack"], ack)
        self.assertEqual(ReplyInbox(self.path).status(_ID)["completion"], saved)
        self.assertEqual(self.sender.acknowledge(ack, request=_ID)["outcome"], "acknowledged")

    def check_race(self, successor, pin, eligible):
        ReplyInbox(self.path).register(**_REGISTER)
        # Observe the actual revision at write time, including any duplicate writes.
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE effects(revision INTEGER);
                CREATE TRIGGER observe_effect AFTER UPDATE OF completion ON requests
                WHEN NEW.completion IS NOT NULL
                BEGIN
                    INSERT INTO effects SELECT revision FROM checkpoint;
                END;
            """)
        barrier = _SPAWN.Barrier(3)
        publish = dict(source=successor, expected_revision=1)
        receive = dict(notice=self.notice, request=_ID, checkpoint=pin)
        publisher = self.start("publish", publish, barrier=barrier)
        workers = []
        for _ in range(2):
            reader, writer = _SPAWN.Pipe(duplex=False)
            self.addCleanup(reader.close)
            with writer:
                worker = self.start("receive_notice", receive, barrier=barrier, pipe=writer)
            workers.append((worker, reader))
        publisher.join(timeout=20)
        self.assertEqual(publisher.exitcode, 0)
        results = []
        for worker, reader in workers:
            self.assertTrue(reader.poll(20))
            results.append(reader.recv())
            worker.join(timeout=5)
            self.assertEqual(worker.exitcode, 0)
        # Resolve any worker that observed revision 1 before publication.
        results.append(self.receive(pin))
        settled = []
        for result in results:
            if result["revision"] == 1:
                self.assert_held(result, "behind")
            else:
                self.assertEqual(result["revision"], 2)
                self.assertEqual(result["gate"]["state"], "ready")
                settled.append(result["outcome"])
        if eligible:
            self.assertCountEqual(settled, ["recorded"] + ["duplicate"] * (len(settled) - 1))
        else:
            self.assertEqual(settled, ["stale"] * len(settled))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute("SELECT * FROM effects").fetchall(), [(2,)] if eligible else []
            )

    def test_advance_past_the_required_prefix_while_two_workers_receive(self):
        self.check_race(_AHEAD, _pin(_MINIMUM), True)

    def test_correction_turns_held_into_stale_without_an_intermediate_effect(self):
        self.check_race(_CORRECTED, _pin(_CORRECTED), False)

    def test_crash_on_either_side_of_recording_a_higher_epoch_while_held(self):
        ReplyInbox(self.path).register(**_REGISTER, ordered=True)
        higher = dict(
            notice=self.notice, request=_ID, checkpoint=issue_checkpoint(_CORRECTED, "qa", epoch=3)
        )
        self.interrupt("receive_notice", higher, "before")
        # A rolled-back observation cannot suppress a subsequent check.
        earlier = issue_checkpoint(_REVIEWED, "qa", unavailable=["build"], epoch=2)
        self.assert_held(self.receive(earlier), "unavailable")
        self.interrupt("receive_notice", higher, "after")
        result = self.receive(issue_checkpoint(_REVIEWED, "qa", epoch=1))
        self.assert_held(result, "older")
        self.assertEqual(result["gate"]["minimum_epoch"], 3)
        self.assertEqual(ReplyInbox(self.path).status(_ID)["state"], "pending")
