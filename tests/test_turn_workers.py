"""Race independent Python and Node workers at the durable clarification boundary."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.clarify import clarification_reply
from premisewire.turns import TurnStore

_ROOT = Path(__file__).resolve().parents[1]
_A, _B = (
    json.loads((_ROOT / "examples" / "rerun" / f"{name}.json").read_bytes())
    for name in ("before", "after")
)
_ANSWER = {"outcome": "answered", "answer": {"status": "unknown"}}

# Each worker waits for one byte before attempting a claim and again inside load.
# A second callback is observable even if the worker never commits a result.
_JS = r"""
import { readFileSync, readSync, writeSync } from 'node:fs';
import { finishTurn } from './integrations/node/turns.mjs';
const [path, turn, wire] = process.argv.slice(1);
const send = event => writeSync(1, event + '\n');
function pause(event) {
  send(event);
  if (readSync(0, Buffer.alloc(1), 0, 1, null) !== 1) throw Error('Parent closed');
}
const pair = ['before','after'].map(name =>
  JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8')));
pause('ready');
try {
  const result = finishTurn(path, {
    session: 'desk', turn, wire, confirmed: 'status', clock: () => 100,
    load() { pause('load'); return pair; },
    latest() { send('latest'); return pair[1].fingerprint; }
  });
  send(JSON.stringify(result));
} catch (err) {
  if (!err.message.includes('consumed')) throw err;
  send('consumed');
}
"""


def _crash_on_commit():
    # In this child alone, interrupt SQLite after the write but before COMMIT.
    connect = sqlite3.connect

    def instrument(*args, **kwargs):
        db = connect(*args, **kwargs)

        def trace(sql):
            if sql == "COMMIT" and db.in_transaction and db.total_changes:
                os._exit(71)

        db.set_trace_callback(trace)
        return db

    sqlite3.connect = instrument


def _worker(path, turn, wire, mode):
    if mode == "uncommitted":
        _crash_on_commit()
    store = TurnStore(path, clock=lambda: 100)

    def pause(event):
        print(event, flush=True)
        if not sys.stdin.buffer.read(1):
            raise EOFError("parent closed")

    def load():
        pause("load")
        return _A, _B

    def latest():
        print("latest", flush=True)
        return _B["fingerprint"]

    pause("ready")
    try:
        result = store.finish(
            wire, session="desk", turn=turn, confirmed="status", load=load, latest=latest
        )
    except WireError as exc:
        if "consumed" not in str(exc):
            raise
        print("consumed")
        return
    if mode == "drop":
        os._exit(72)
    print(canonical(result))


class TurnWorkersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if (
            cls.node
            and subprocess.run(
                [cls.node, "--input-type=module", "-e", "import 'node:sqlite'"],
                capture_output=True,
                timeout=10,
            ).returncode
        ):
            cls.node = None

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "turns #1.sqlite"
        TurnStore.create(self.path)
        self.reader = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.wires = {}

    def store(self, now=100):
        return TurnStore(self.path, clock=lambda: now)

    def issue(self, turn, replaces=None):
        q = self.store().issue(
            session="desk",
            turn=turn,
            case_id="parcel",
            mode="focused",
            anchor="receipt",
            baseline=_A["fingerprint"],
            observed=_B["fingerprint"],
            grant="both",
            expires_at=200,
            replaces=replaces,
        )
        self.wires[turn] = canonical(clarification_reply(q, "switch"))

    def start(self, turn, mode="python"):
        args = [str(self.path), turn, self.wires[turn]]
        if mode == "node":
            if not self.node:
                self.skipTest("node:sqlite required")
            cmd = [self.node, "--no-warnings", "--input-type=module", "-e", _JS, *args]
        else:
            cmd = [sys.executable, __file__, "--worker", *args, mode]
        worker = subprocess.Popen(cmd, cwd=_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

        def cleanup():
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=5)
            worker.stdin.close()
            worker.stdout.close()

        self.addCleanup(cleanup)
        self.assertEqual(self.event(worker), "ready")
        return worker

    def event(self, worker):
        return self.reader.submit(worker.stdout.readline).result(timeout=15).decode().strip()

    def resume(self, worker):
        worker.stdin.write(b".")
        worker.stdin.flush()

    def blocked(self, turn, mode):
        worker = self.start(turn, mode)
        self.resume(worker)
        self.assertEqual(self.event(worker), "load")
        self.assertEqual(self.state(turn), "claimed")
        return worker

    def done(self, worker, code=0):
        self.assertEqual(worker.wait(timeout=15), code)
        self.assertEqual(worker.stdout.read(), b"")

    def result(self, worker, expected):
        self.resume(worker)
        self.assertEqual(self.event(worker), "latest")
        self.assertEqual(json.loads(self.event(worker)), expected)
        self.done(worker)

    def state(self, turn, now=100):
        return self.store(now).status(turn=turn, session="desk")["state"]

    def consumed(self, turn, state):
        self.assertEqual(self.state(turn), state)
        with self.assertRaisesRegex(WireError, "consumed"):
            self.store().finish(
                self.wires[turn],
                session="desk",
                turn=turn,
                confirmed="status",
                load=self.fail,
                latest=self.fail,
            )
        self.assertEqual(self.state(turn), state)

    def test_python_and_node_contend_before_any_evidence_returns(self):
        self.issue("first")
        workers = [self.start("first", mode) for mode in ("node", "python")]
        for worker in workers:
            self.resume(worker)
        events = [self.event(worker) for worker in workers]
        self.assertCountEqual(events, ["load", "consumed"])
        self.done(workers[events.index("consumed")])
        self.assertEqual(self.state("first"), "claimed")
        self.result(workers[events.index("load")], _ANSWER)
        self.consumed("first", "answered")

    def test_uncommitted_claim_rolls_back_but_lost_ack_does_not(self):
        self.issue("first")
        worker = self.start("first", "uncommitted")
        self.resume(worker)
        self.done(worker, 71)
        self.assertEqual(self.state("first"), "pending")

        retry = self.blocked("first", "drop")
        self.resume(retry)
        self.assertEqual(self.event(retry), "latest")
        self.done(retry, 72)
        self.consumed("first", "answered")

    def test_kill_during_load_requires_explicit_new_turn(self):
        self.issue("first")
        worker = self.blocked("first", "python")
        worker.kill()
        self.assertNotEqual(worker.wait(timeout=10), 0)
        self.consumed("first", "claimed")
        peer = "node" if self.node else "python"
        retry = self.start("first", peer)
        self.resume(retry)
        self.assertEqual(self.event(retry), "consumed")
        self.done(retry)

        self.issue("next", replaces="first")
        self.consumed("first", "replaced")
        self.result(self.blocked("next", peer), _ANSWER)
        self.consumed("next", "answered")

    def test_another_process_can_stop_an_inflight_read(self):
        for mode in ("python", "node") if self.node else ("python",):
            for reason in ("cancelled", "revoked", "replaced", "expired"):
                turn = f"{mode}-{reason}"
                with self.subTest(turn=turn):
                    self.issue(turn)
                    worker = self.blocked(turn, mode)
                    if reason == "cancelled":
                        self.store().close(session="desk", turn=turn, reason="cancelled")
                    elif reason == "revoked":
                        self.store().restrict(session="desk", turn=turn, grant="receipt")
                    elif reason == "replaced":
                        self.issue(f"{turn}-next", replaces=turn)
                    else:
                        self.assertEqual(self.state(turn, now=200), "expired")
                    self.consumed(turn, reason)
                    self.result(worker, {"outcome": reason, "answer": None})
                    self.consumed(turn, reason)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        _worker(*sys.argv[2:])
    else:
        unittest.main()
