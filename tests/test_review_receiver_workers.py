"""Crash and race actual Node processes against one local recipient database."""

import json
import os
import selectors
import shutil
import signal
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from premisewire import WireError, canonical
from premisewire.review_exchange import (
    ReviewExchange,
    verify_exchange_receipt,
    withdraw_exchange_offer,
)
from premisewire.review_refs import review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_ROUTE = dict(sender="build", recipient="pack", task="release-42")
_REQUEST = "report"
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]

# Instrument only this process. The parent can kill the worker with an open
# transaction, or after COMMIT returns and before it transmits its reply.
_WORKER = r"""
import assert from 'node:assert/strict';
import { readSync, writeSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { confirmReview } from './integrations/node/review-exchange.mjs';
import { acceptReview, readReview, reviewReceipt, withdrawReview }
  from './integrations/node/review-receiver.mjs';

const { operation, gate, source, host, request, slots, offer, notice } = JSON.parse(process.argv[1]);

function pause() {
  writeSync(1, gate + '\n');
  assert.equal(readSync(0, Buffer.alloc(1), 0, 1, null), 1);
}

if (gate === 'before' || gate === 'after') {
  const exec = DatabaseSync.prototype.exec;
  DatabaseSync.prototype.exec = function(sql) {
    if (/\bBEGIN IMMEDIATE\b/i.test(sql)) {
      // Encourage a spill so the next worker may need to recover a hot journal.
      exec.call(this, 'PRAGMA cache_size=1; PRAGMA cache_spill=1');
    }
    if (/\bCOMMIT\b/i.test(sql) && this.prepare('SELECT total_changes() AS n').get().n > 0) {
      const table = operation === 'accept' ? 'review_exchanges' : 'review_withdrawals';
      const row = this.prepare('SELECT offer FROM ' + table + ' WHERE request=?').get(request);
      assert.equal(row.offer, offer.id);
      if (gate === 'before') {
        this.prepare('PRAGMA integrity_check').all();
        pause();
      }
      const result = exec.call(this, sql);
      if (gate === 'after') pause();
      return result;
    }
    return exec.call(this, sql);
  };
}

let probes = 0;
function confirm(probe) {
  probes++;
  const reply = confirmReview(request, probe, slots, source);
  if (gate === 'reply' || gate === 'offline') pause();
  if (gate === 'offline') throw new Error('connection closed');
  return reply;
}
const operations = {
  accept: () => acceptReview(request, offer, slots, host, confirm),
  read: () => readReview(request, slots, host, confirm),
  receipt: () => reviewReceipt(request, host),
  withdraw: () => withdrawReview(request, notice, host)
};
let result;
try {
  result = await operations[operation]();
} catch (error) {
  assert.equal(error.message, 'Review unavailable. Ask the host to refresh the review.');
  result = null;
}
writeSync(1, JSON.stringify({ result, probes }));
"""


def _sqlite():
    return (
        _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


def _host(host):
    return {"caseId" if k == "case_id" else k: str(v) for k, v in host.items()} | _ROUTE


@unittest.skipUnless(os.name == "posix" and _sqlite(), "requires POSIX pipes and node:sqlite")
class ReceiverWorkers(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        producer, _ = _write_case(root / "sender", "mira")
        recipient, _ = _write_case(root / "recipient #1", "mira")
        self.db = recipient["database"]
        self.source = ReviewExchange(
            producer["database"], case_id="reviewtool", reviewer="mira", **_ROUTE
        )
        self.receiver = ReviewExchange(self.db, case_id="reviewtool", reviewer="mira", **_ROUTE)
        keys = ("feed", "expected", "pending", "packets")
        self.local = dict(slots=_SLOTS, **{key: recipient[key] for key in keys})
        self.remote = dict(slots=_SLOTS, **{key: producer[key] for key in keys})
        self.offer = self.source.offer(_REQUEST, **self.remote)
        self.expected = review_values(_SLOTS, **recipient)
        self.frame = dict(
            source=_host(producer),
            host=_host(recipient),
            request=_REQUEST,
            slots=_SLOTS,
            offer=self.offer,
            notice=withdraw_exchange_offer(self.offer),
        )

    def start(self, operation, gate=None):
        frame = canonical(dict(self.frame, operation=operation, gate=gate))
        child = self.enterContext(
            subprocess.Popen(
                [_NODE, "--no-warnings", "--input-type=module", "-e", _WORKER, frame],
                cwd=_ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        )
        self.addCleanup(self.stop, child)
        if gate:
            with selectors.DefaultSelector() as events:
                events.register(child.stdout, selectors.EVENT_READ)
                self.assertTrue(events.select(timeout=20), f"{operation} did not reach {gate}")
            line = child.stdout.readline()
            if line != (gate + "\n").encode():
                self.fail(
                    f"missed {operation} {gate}: {line!r} {child.communicate(timeout=5)[1]!r}"
                )
        return child

    @staticmethod
    def stop(child):
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)

    def interrupt(self, operation, gate):
        child = self.start(operation, gate)
        self.stop(child)
        self.assertEqual(child.returncode, -signal.SIGKILL)
        if gate == "before":
            # Check the journal's presence without opening the database.
            self.assertGreater(Path(str(self.db) + "-journal").stat().st_size, 0)

    @staticmethod
    def resume(worker):
        worker.stdin.write(b".")
        worker.stdin.flush()

    def finish(self, worker, probes=0, *, paused=True):
        if isinstance(worker, str):
            worker = self.start(worker)
        elif paused:
            self.resume(worker)
        stdout, stderr = worker.communicate(timeout=20)
        self.assertEqual(worker.returncode, 0, stderr)
        self.assertFalse(stderr)
        data = json.loads(stdout)
        self.assertEqual(data["probes"], probes)
        return data["result"]

    def integrity(self):
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_only_committed_arrival_survives_and_retries_without_probe(self):
        # The second worker must do another write to reach its own commit
        # boundary. No Python connection can recover the journal for it.
        self.interrupt("accept", "before")
        self.interrupt("accept", "after")
        receipt = self.finish("accept")
        self.assertTrue(verify_exchange_receipt(self.offer, receipt))
        self.assertEqual(receipt, self.receiver.receipt(_REQUEST))
        self.assertEqual(self.finish("read", 1), self.expected)
        self.integrity()

    def test_interrupted_withdrawal_preserves_receipt_and_retry_is_idempotent(self):
        receipt = self.finish("accept", 1)
        self.interrupt("withdraw", "before")
        self.assertEqual(self.finish("read", 1), self.expected)
        self.integrity()
        self.interrupt("withdraw", "after")
        self.assertIsNone(self.finish("read"))
        self.assertEqual(receipt, self.finish("receipt"))
        ack = self.finish("withdraw")
        self.assertTrue(self.source.verify_withdrawal(_REQUEST, self.offer, ack))
        self.assertEqual(ack, self.receiver.withdraw(_REQUEST, self.frame["notice"]))
        self.assertEqual(self.finish("accept"), receipt)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM review_withdrawals").fetchone()[0], 1)
        self.integrity()

    def confirm(self, probe):
        return self.source.confirm(_REQUEST, probe, **self.remote)

    def test_python_accept_is_first_opener_after_uncommitted_arrival(self):
        self.interrupt("accept", "before")
        receipt = self.receiver.accept(_REQUEST, self.offer, confirm=self.confirm, **self.local)
        self.assertTrue(verify_exchange_receipt(self.offer, receipt))
        self.assertEqual(self.finish("accept"), receipt)
        self.integrity()

    def test_python_receipt_is_first_opener_after_uncommitted_withdrawal(self):
        receipt = self.finish("accept", 1)
        self.interrupt("withdraw", "before")
        self.assertEqual(self.receiver.receipt(_REQUEST), receipt)
        self.receiver.withdraw(_REQUEST, self.frame["notice"])
        self.assertIsNone(self.finish("read"))
        self.assertEqual(self.finish("receipt"), receipt)
        self.integrity()

    def test_python_read_is_first_opener_after_uncommitted_withdrawal(self):
        self.finish("accept", 1)
        self.interrupt("withdraw", "before")
        self.assertEqual(
            self.receiver.read(_REQUEST, confirm=self.confirm, **self.local), self.expected
        )
        self.finish("withdraw")
        with self.assertRaises(WireError):
            self.receiver.read(_REQUEST, confirm=self.confirm, **self.local)
        self.integrity()

    def test_notice_overtakes_initial_acceptance(self):
        pending = self.start("accept", "reply")
        ack = self.finish("withdraw")
        self.assertTrue(self.source.verify_withdrawal(_REQUEST, self.offer, ack))
        self.assertIsNone(self.finish(pending, 1))
        self.assertIsNone(self.finish("accept"))
        with self.assertRaises(WireError):
            self.receiver.receipt(_REQUEST)
        self.integrity()

    def test_notice_overtakes_read_without_losing_arrival(self):
        receipt = self.finish("accept", 1)
        pending = self.start("read", "reply")
        ack = self.finish("withdraw")
        self.assertTrue(self.source.verify_withdrawal(_REQUEST, self.offer, ack))
        self.assertIsNone(self.finish(pending, 1))
        self.assertEqual(self.receiver.receipt(_REQUEST), receipt)
        self.integrity()

    def test_two_acceptors_commit_exactly_one_arrival(self):
        # Create the receiver tables through the Python API. Count committed
        # inserts even if a later implementation replaces an identical row.
        self.receiver.accept(
            "seed",
            self.source.offer("seed", **self.remote),
            confirm=lambda probe: self.source.confirm("seed", probe, **self.remote),
            **self.local,
        )
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                CREATE TABLE arrivals(request TEXT);
                CREATE TRIGGER count_arrivals AFTER INSERT ON review_exchanges
                BEGIN INSERT INTO arrivals VALUES (new.request); END;
            """)
        workers = [self.start("accept", "reply") for _ in range(2)]
        for worker in workers:
            self.resume(worker)
        receipts = [self.finish(worker, 1, paused=False) for worker in workers]
        self.assertEqual(receipts, [self.receiver.receipt(_REQUEST)] * 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT request FROM arrivals").fetchall(), [(_REQUEST,)])
        self.integrity()

    def test_worker_losing_confirmation_recovers_competitors_exact_arrival(self):
        pending = self.start("accept", "offline")
        receipt = self.finish("accept", 1)
        self.assertTrue(verify_exchange_receipt(self.offer, receipt))
        self.assertEqual(self.finish(pending, 1), receipt)
        self.integrity()

    def test_workers_cannot_recover_a_different_offer_for_the_same_request(self):
        # Both workers passed the initial lookup. The winner binds a different
        # field order while they wait. Even the worker whose probe succeeded
        # must not acknowledge or overwrite that other arrival.
        waiting = [self.start("accept", gate) for gate in ("reply", "offline")]
        slots = _SLOTS[::-1]
        offer = self.source.offer(_REQUEST, **dict(self.remote, slots=slots))
        self.assertNotEqual(offer, self.offer)
        self.frame.update(slots=slots, offer=offer)
        receipt = self.finish("accept", 1)
        self.assertTrue(verify_exchange_receipt(offer, receipt))
        for worker in waiting:
            self.assertIsNone(self.finish(worker, 1))
        self.assertEqual(self.receiver.receipt(_REQUEST), receipt)
        self.assertEqual(self.finish("read", 1), self.expected[::-1])
        self.integrity()
