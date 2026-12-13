"""Exercise the local decision boundary across independent Python interpreters."""

import multiprocessing
import os
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, WireError, issue_reply, verify_reply

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_REQUEST = "review-29"
_REPLACEMENT = "review-30"
_SPAWN = multiprocessing.get_context("spawn")


def _compete(path, node, operation, barrier, result):
    inbox = ReplyInbox(path)
    reply = issue_reply(_BEFORE, _REVIEWED, node, request=_REQUEST)
    transaction = inbox._transaction

    def compete_for_lock(**kwargs):
        # Finish parsing the larger publication or replacement before releasing
        # either worker so a small reply has no built-in head start.
        barrier.wait(timeout=15)
        return transaction(**kwargs)

    inbox._transaction = compete_for_lock
    if operation == "deliver":
        result.send(inbox.deliver(reply, request=_REQUEST))
    elif operation == "replace":
        try:
            replacement = inbox.register(
                _BEFORE, _REVIEWED, node, request=_REPLACEMENT, replaces=_REQUEST
            )
        except WireError as exc:
            if "pending" not in str(exc):
                raise
            replacement = None
        result.send(replacement)
    else:
        absent = [] if operation == "advance" else [operation]
        try:
            head = inbox.publish(_LATEST, expected_revision=1, unavailable=absent)
        except WireError as exc:
            if "expected revision" not in str(exc):
                raise
            head = None
        result.send(head)


def _interrupt(path, stage, operation):
    inbox = ReplyInbox(path)
    transaction = inbox._transaction

    @contextmanager
    def stop_worker(*, write=False, **kwargs):
        with transaction(write=write, **kwargs) as db:
            yield db
            if write:
                # A read or an exception before the update was written is
                # not a simulation of losing a worker in the commit window.
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected a pending write")
                if stage == "before":
                    os._exit(71)
        if write:
            os._exit(72)

    inbox._transaction = stop_worker
    if operation == "publish":
        inbox.publish(_LATEST, expected_revision=1)
        return
    reply = issue_reply(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
    inbox.deliver(reply, request=_REQUEST)


class InboxProcessTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "inbox.db"
        ReplyInbox(self.path).publish(_REVIEWED, expected_revision=0)

    def start(self, target, *args):
        process = _SPAWN.Process(target=target, args=(self.path, *args))
        process.start()

        def cleanup():
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()

        self.addCleanup(cleanup)
        return process

    def race(self, node, *operations):
        barrier = _SPAWN.Barrier(len(operations))
        workers = []
        for operation in operations:
            reader, writer = _SPAWN.Pipe(duplex=False)
            self.addCleanup(reader.close)
            with writer:
                process = self.start(_compete, node, operation, barrier, writer)
            workers.append((process, reader))
        results = []
        for process, reader in workers:
            self.assertTrue(reader.poll(25), "worker did not respond")
            results.append(reader.recv())
            process.join(timeout=5)
            self.assertEqual(process.exitcode, 0)
        return results

    def check_delivery_race(self, node):
        ReplyInbox(self.path).register(_BEFORE, _REVIEWED, node, request=_REQUEST)
        reply = issue_reply(_BEFORE, _REVIEWED, node, request=_REQUEST)
        first, second, head = self.race(node, "deliver", "deliver", "advance")
        reopened = ReplyInbox(self.path)
        self.assertEqual(head, reopened.checkpoint())
        self.assertEqual(head["revision"], 2)
        status = reopened.status(_REQUEST)
        expected = {
            rev: verify_reply(
                reply, node, request=_REQUEST, before=_BEFORE, reviewed=_REVIEWED, latest=latest
            )
            for rev, latest in ((1, _REVIEWED), (2, _LATEST))
        }
        for result in (first, second):
            self.assertEqual(result["delivery"], expected[result["revision"]])
            self.assertEqual(result["completion"], status["completion"])
        outcomes = [first["outcome"], second["outcome"]]
        if node == "qa" and first["revision"] == second["revision"] == 2:
            # The writer won. Both workers saw the change before either could commit.
            self.assertEqual(outcomes, ["stale", "stale"])
            self.assertEqual(status["state"], "pending")
            self.assertIsNone(status["completion"])
        else:
            self.assertCountEqual(outcomes, ["recorded", "duplicate"])
            winner = (first, second)[outcomes.index("recorded")]
            self.assertTrue(winner["delivery"]["current"])
            self.assertEqual(winner["revision"], min(first["revision"], second["revision"]))
            self.assertEqual(status["state"], "completed")
            self.assertEqual(status["completion"]["revision"], winner["revision"])
            self.assertEqual(status["completion"]["delivery"], winner["delivery"])

    def test_two_deliveries_race_a_relevant_correction(self):
        self.check_delivery_race("qa")

    def test_two_deliveries_race_an_unrelated_correction(self):
        self.check_delivery_race("support")

    def test_current_delivery_and_replacement_cannot_both_win(self):
        ReplyInbox(self.path).register(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
        delivery, replacement = self.race("qa", "deliver", "replace")
        reopened = ReplyInbox(self.path)
        old = reopened.status(_REQUEST)
        if replacement is None:
            self.assertEqual(delivery["outcome"], "recorded")
            self.assertEqual(old["state"], "completed")
            self.assertEqual(old["completion"], delivery["completion"])
            with self.assertRaisesRegex(WireError, "unknown request"):
                reopened.status(_REPLACEMENT)
            winner = _REQUEST
        else:
            self.assertEqual(delivery["outcome"], "superseded")
            self.assertEqual(old["state"], "superseded")
            for record in (delivery, old):
                self.assertEqual(record["superseded_by"], _REPLACEMENT)
                self.assertIsNone(record["completion"])
            self.assertEqual(replacement, reopened.status(_REPLACEMENT))
            self.assertEqual(replacement["state"], "pending")
            reply = issue_reply(_BEFORE, _REVIEWED, "qa", request=_REPLACEMENT)
            self.assertEqual(reopened.deliver(reply, request=_REPLACEMENT)["outcome"], "recorded")
            winner = _REPLACEMENT

        final = ReplyInbox(self.path)
        self.assertEqual(final.pending(), {"requests": [], "next": None})
        self.assertEqual(final.status(_REQUEST), old)
        self.assertEqual(final.status(winner)["completion"]["delivery"]["request"], winner)

    def test_only_one_publisher_can_replace_the_same_revision(self):
        first, second = self.race("qa", "build", "docs")
        self.assertEqual([first, second].count(None), 1)
        head = ReplyInbox(self.path).checkpoint()
        self.assertEqual(head, first or second)
        self.assertEqual(head["revision"], 2)
        self.assertEqual(head["unavailable"], ["build" if first else "docs"])

    def interrupt(self, operation, stage):
        process = self.start(_interrupt, stage, operation)
        process.join(timeout=15)
        self.assertEqual(process.exitcode, 71 if stage == "before" else 72)

    def test_interrupted_publication_only_invalidates_the_reply_after_commit(self):
        inbox = ReplyInbox(self.path)
        initial = inbox.checkpoint()
        pending = inbox.register(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
        self.interrupt("publish", "before")
        self.assertEqual(ReplyInbox(self.path).checkpoint(), initial)
        self.assertEqual(ReplyInbox(self.path).status(_REQUEST), pending)

        self.interrupt("publish", "after")
        reopened = ReplyInbox(self.path)
        self.assertEqual(reopened.checkpoint()["revision"], 2)
        reply = issue_reply(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
        result = reopened.deliver(reply, request=_REQUEST)
        self.assertEqual(result["outcome"], "stale")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["delivery"]["origins"], ["build"])
        self.assertEqual(reopened.status(_REQUEST)["state"], "pending")

    def test_lost_worker_before_commit_then_lost_acknowledgement_after_commit(self):
        pending = ReplyInbox(self.path).register(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
        self.assertEqual(pending["state"], "pending")
        self.interrupt("deliver", "before")
        self.assertEqual(ReplyInbox(self.path).status(_REQUEST), pending)

        self.interrupt("deliver", "after")
        reopened = ReplyInbox(self.path)
        completed = reopened.status(_REQUEST)
        self.assertEqual(completed["state"], "completed")
        self.assertEqual(completed["completion"]["revision"], 1)
        self.assertTrue(completed["completion"]["delivery"]["current"])
        reopened.publish(_LATEST, expected_revision=1)
        reply = issue_reply(_BEFORE, _REVIEWED, "qa", request=_REQUEST)
        result = ReplyInbox(self.path).deliver(reply, request=_REQUEST)
        self.assertEqual(result["outcome"], "duplicate")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["delivery"]["state"], "stale")
        self.assertEqual(result["completion"], completed["completion"])
        self.assertEqual(ReplyInbox(self.path).status(_REQUEST)["completion"], result["completion"])
