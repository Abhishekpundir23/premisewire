"""Restart delivery on either side of commit and interleave real desk transactions."""

import multiprocessing
import os
import sqlite3
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_checkpoint import save_review_draft
from premisewire.review_delivery import ReviewDelivery
from premisewire.review_refs import review_refs
from premisewire.tracked import TrackedTurnStore

_REQUEST = "release"
_SPAWN = multiprocessing.get_context("spawn")


def _worker(channel, route, files, mode):
    # The child receives only file locations, case and recipient. The original
    # selection and pins must be recovered from the authority after a restart.
    transaction = TrackedTurnStore._transaction

    @contextmanager
    def instrument(store, **options):
        writing = not options.get("read_only")
        if writing and mode == "race":
            channel.send("ready")
            if not channel.poll(30) or channel.recv() != "commit":
                raise RuntimeError("missing release signal")
        with transaction(store, **options) as db:
            yield db
            if writing and mode == "rollback":
                count = db.execute("SELECT count(*) FROM transitions WHERE state='accepted'")
                if count.fetchone()[0] == 1 and db.in_transaction:
                    os._exit(71)
                raise RuntimeError("expected one uncommitted acceptance")

    with channel, patch.object(TrackedTurnStore, "_transaction", instrument):
        try:
            receipt = ReviewDelivery(**route).deliver(_REQUEST, **files)
        except WireError:
            channel.send(None)
        else:
            if mode == "lost":
                os._exit(72)
            channel.send(receipt)


def _close(worker):
    if worker.is_alive():
        worker.kill()
    worker.join(10)
    worker.close()


@unittest.skipUnless(os.name == "posix", "local POSIX checkpoints")
class DeliveryWorkers(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.host, self.notes = _write_case(root / "host", "mira")
        self.route = {k: self.host[k] for k in ("case_id", "reviewer", "database")}
        self.files = {k: self.host[k] for k in ("feed", "pending", "packets")}
        self.files["checkpoint"] = root / "draft"
        slots = [dict(id="brief", field="status")]
        refs = review_refs(slots, **self.host)
        digest = save_review_draft(self.files["checkpoint"], canonical(refs), refs)
        self.desk = ReviewDelivery(**self.route)
        self.intent = self.desk.enqueue(
            _REQUEST, slots=slots, expected=self.host["expected"], digest=digest
        )
        # An independent log in this disposable database counts committed
        # transitions even when the worker never returns a receipt.
        with closing(sqlite3.connect(self.host["database"])) as db:
            db.executescript("""
                CREATE TABLE transitions(state TEXT);
                CREATE TRIGGER counted AFTER UPDATE OF state ON review_deliveries
                BEGIN INSERT INTO transitions VALUES(new.state); END;
            """)

    def states(self):
        with closing(sqlite3.connect(self.host["database"])) as db:
            return [row[0] for row in db.execute("SELECT state FROM transitions ORDER BY rowid")]

    def start(self, mode):
        parent, child = _SPAWN.Pipe()
        self.addCleanup(parent.close)
        with child:
            worker = _SPAWN.Process(target=_worker, args=(child, self.route, self.files, mode))
            worker.start()
        self.addCleanup(_close, worker)
        if mode == "race":
            self.assertTrue(parent.poll(30))
            self.assertEqual(parent.recv(), "ready")
        return worker, parent

    def finish(self, pair, code=0):
        worker, channel = pair
        worker.join(30)
        self.assertEqual(worker.exitcode, code)
        if not code:
            return channel.recv()

    def test_crashes_before_and_after_commit_then_access_lost(self):
        self.finish(self.start("rollback"), 71)
        self.assertEqual(self.states(), [])
        self.assertEqual(self.desk.status(_REQUEST)["state"], "pending")
        with self.assertRaises(WireError):
            self.desk.receipt(_REQUEST)
        self.finish(self.start("lost"), 72)
        self.assertEqual(self.states(), ["accepted"])
        _change("revoke", self.host, self.notes)
        self.files["checkpoint"].unlink()
        receipt = self.finish(self.start("retry"))
        self.assertEqual(receipt["id"], self.intent["id"])
        self.assertEqual(receipt, self.desk.receipt(_REQUEST))
        with self.assertRaises(WireError):
            self.desk.read(_REQUEST, **self.files)
        self.desk.acknowledge(_REQUEST, receipt)
        self.desk.acknowledge(_REQUEST, receipt)
        self.assertEqual(self.states(), ["accepted", "acknowledged"])

    def test_two_workers_only_commit_once(self):
        racers = [self.start("race") for _ in range(2)]
        for _, channel in racers:
            channel.send("commit")
        receipts = [self.finish(pair) for pair in racers]
        self.assertEqual(receipts, [self.desk.receipt(_REQUEST)] * 2)
        with self.assertRaises(WireError):
            self.desk.cancel(_REQUEST)
        self.assertEqual(self.states(), ["accepted"])

    def test_cancel_while_delivery_is_in_flight(self):
        pair = self.start("race")
        self.desk.cancel(_REQUEST)
        pair[1].send("commit")
        self.assertIsNone(self.finish(pair))
        self.assertEqual(self.states(), ["cancelled"])

    def changed(self, event):
        pair = self.start("race")
        _change(event, self.host, self.notes)
        pair[1].send("commit")
        self.assertIsNone(self.finish(pair))
        self.assertEqual(self.states(), [])
        self.assertEqual(self.desk.status(_REQUEST)["state"], "pending")

    def test_revocation_wins_before_commit(self):
        self.changed("revoke")

    def test_unselected_neighbor_confirmed_before_commit(self):
        self.changed("confirm")

    def test_publication_wins_before_commit(self):
        self.changed("publish")
