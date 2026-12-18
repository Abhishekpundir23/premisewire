"""Interrupt producer commits and race independent workers on one local authority."""

import multiprocessing
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError
from premisewire.review_exchange import ReviewExchange, withdraw_exchange_offer
from premisewire.review_outbox import ReviewOutbox
from premisewire.tracked import TrackedTurnStore

_BEFORE, _AFTER = 71, 72
_ROUTE = dict(case_id="reviewtool", reviewer="mira", recipient="desk", task="release-7")


def _interrupt(path, code, operation, args, kwargs):
    transaction = TrackedTurnStore._transaction

    @contextmanager
    def instrument(store, **options):
        with transaction(store, **options) as db:
            if not options.get("read_only"):
                # Encourage dirty pages to spill before the process dies. A small
                # transaction can otherwise roll back by losing only cached data.
                db.execute("PRAGMA cache_size=1")
                db.execute("PRAGMA cache_spill=1")
            yield db
            changed = db.total_changes > 0
            if changed and not db.in_transaction:
                raise RuntimeError("missed the commit boundary")
            if changed and code == _BEFORE:
                db.execute("PRAGMA integrity_check").fetchall()
                os._exit(_BEFORE)
        if changed:
            os._exit(_AFTER)

    with patch.object(TrackedTurnStore, "_transaction", instrument):
        if operation in ("revoke", "publish"):
            _change(operation, *args)
        else:
            outbox = ReviewOutbox(path, sender="build")
            getattr(outbox, operation)(*args, **kwargs)
    raise RuntimeError("worker performed no write")


class OutboxWorkers(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(self.root / "producer", "mira")
        self.path = self.host["database"]
        self.files = {k: self.host[k] for k in ("feed", "pending", "packets", "expected")}
        self.files["slots"] = [dict(id="brief", field="status")]
        self.source = ReviewExchange(self.path, sender="build", **_ROUTE)

    def outbox(self):
        return ReviewOutbox(self.path, sender="build")

    def receiver(self):
        path = self.root / "recipient.db"
        TrackedTurnStore.create(path)
        return ReviewExchange(path, sender="build", **_ROUTE)

    def interrupt(self, code, operation, *args, **kwargs):
        worker = multiprocessing.get_context("spawn").Process(
            target=_interrupt, args=(self.path, code, operation, args, kwargs)
        )
        worker.start()
        try:
            worker.join(30)
            self.assertEqual(worker.exitcode, code)
        finally:
            if worker.is_alive():
                worker.kill()
            worker.join(10)
            worker.close()

    def recovered(self):
        # Exercise the application before any test-only connection can recover
        # a hot rollback journal.
        rows = self.outbox().pending()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        return rows

    def test_only_committed_issues_are_retired_after_an_exit(self):
        expected = self.source.offer("saved", **self.files)
        for code, request in ((_BEFORE, "aborted"), (_AFTER, "saved")):
            self.interrupt(code, "issue", request, **_ROUTE, **self.files)
            self.assertEqual(self.recovered(), [])
        # Neither caller received an offer. A subsequent revocation must still
        # reach the registered request, without canceling the rolled-back one.
        _change("revoke", self.host, self.notes)
        (item,) = self.outbox().pending()
        self.assertEqual(item["request"], "saved")
        self.assertEqual(item["notice"], withdraw_exchange_offer(expected))

    def test_issue_recovers_an_interrupted_publication_before_the_first_poll(self):
        self.outbox().issue("first", **_ROUTE, **self.files)
        self.interrupt(_BEFORE, "publish", self.host, self.notes)
        # The next operation may be an issue. Its initial evidence check must
        # be able to recover even if no withdrawal worker has polled yet.
        self.outbox().issue("second", **_ROUTE, **self.files)
        self.assertEqual(self.recovered(), [])
        self.interrupt(_AFTER, "publish", self.host, self.notes)
        self.assertCountEqual([r["request"] for r in self.recovered()], ["first", "second"])
        with self.assertRaises(WireError):
            self.outbox().issue("third", **_ROUTE, **self.files)

    def test_revoke_and_acknowledgement_survive_only_after_commit(self):
        offer = self.outbox().issue("first", **_ROUTE, **self.files)
        other = dict(_ROUTE, recipient="archive")
        self.outbox().issue("second", **other, **self.files)
        self.interrupt(_BEFORE, "revoke", self.host, self.notes)
        self.assertEqual(self.recovered(), [])
        self.assertEqual(self.source.offer("first", **self.files), offer)
        self.interrupt(_AFTER, "revoke", self.host, self.notes)
        rows = self.recovered()
        self.assertCountEqual([r["recipient"] for r in rows], ["desk", "archive"])
        with self.assertRaises(WireError):
            self.source.offer("first", **self.files)

        # Lost acknowledgement after a remote commit. No draft or current
        # authority files should be needed to replay the producer's queue.
        for key in ("feed", "pending", "packets"):
            self.files[key].unlink()
        first = next(r for r in rows if r["recipient"] == "desk")
        second = next(r for r in rows if r["recipient"] == "archive")
        ack = self.receiver().withdraw("first", first["notice"])
        args = (first["sequence"], ack)
        self.interrupt(_BEFORE, "acknowledge", *args, recipient="desk")
        self.assertEqual(self.recovered(), rows)
        self.interrupt(_AFTER, "acknowledge", *args, recipient="desk")
        self.assertEqual(self.recovered(), [second])
        self.assertIs(self.outbox().acknowledge(*args, recipient="desk"), False)
        _change("publish", self.host, self.notes)
        self.assertEqual(self.outbox().pending(), [second])

    def test_correction_between_snapshot_and_issue_cannot_leave_a_registration(self):
        snapshot = ReviewExchange._snapshot
        changed = False

        def outdated(exchange, *args, **kwargs):
            nonlocal changed
            checked = snapshot(exchange, *args, **kwargs)
            # The selected cell is Brief. Confirm a neighboring Audit ticket.
            _change("confirm", self.host, self.notes)
            changed = True
            return checked

        with patch.object(ReviewExchange, "_snapshot", outdated), self.assertRaises(WireError):
            self.outbox().issue("late", **_ROUTE, **self.files)
        self.assertTrue(changed)
        _change("publish", self.host, self.notes)
        self.assertEqual(self.outbox().pending(), [])

    def test_competing_issuers_cannot_rebind_the_same_request_to_another_task(self):
        snapshot = ReviewExchange._snapshot
        barrier = Barrier(2, timeout=15)

        def simultaneous(exchange, *args, **kwargs):
            checked = snapshot(exchange, *args, **kwargs)
            barrier.wait()
            return checked

        def issue(task):
            try:
                offer = self.outbox().issue("shared", **dict(_ROUTE, task=task), **self.files)
            except WireError:
                return None
            return task, withdraw_exchange_offer(offer)

        tasks = ["release-1", "release-2"]
        with (
            patch.object(ReviewExchange, "_snapshot", simultaneous),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            replies = list(pool.map(issue, tasks, timeout=25))
        self.assertEqual(replies.count(None), 1)
        self.assertEqual([issue(task) for task in tasks], replies)
        _change("publish", self.host, self.notes)
        (item,) = self.outbox().pending()
        self.assertIn((item["task"], item["notice"]), replies)

    def test_two_relays_can_repeat_delivery_but_only_one_closes_the_item(self):
        self.outbox().issue("first", **_ROUTE, **self.files)
        _change("revoke", self.host, self.notes)
        receiver = self.receiver()
        barrier = Barrier(2, timeout=15)

        def deliver():
            queue = self.outbox()
            (item,) = queue.pending()
            ack = receiver.withdraw(item["request"], item["notice"])
            barrier.wait()
            return queue.acknowledge(item["sequence"], ack, recipient="desk")

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(deliver) for _ in range(2)]
            self.assertCountEqual([job.result(timeout=25) for job in jobs], [True, False])
        self.assertEqual(self.outbox().pending(), [])
