"""Put a real writer between the final external observation and a worker's decision."""

import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.clarify import clarification_reply
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore

_ROOT = Path(__file__).resolve().parents[1]
_KEY = dict(turn="first", session="desk")
# Three passing captures. Only the last invalidates the earlier receipt.
_cases = {c["id"]: c for c in demo_plan()["cases"]}
_A, _B = (_cases["run-02-1"][side] for side in ("before", "after"))
_C = _cases["run-02-2"]["after"]

# A zero-timeout probe establishes actual contention after latest() returns.
# Instrument only the isolated test worker, leaving its normal transaction intact.
_JS = r"""
import assert from 'node:assert/strict';
import {readSync, writeSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {finishTrackedTurn} from './integrations/node/turns.mjs';

const [path,wire,captures] = process.argv.slice(1);
const pair = JSON.parse(captures);
function pause(event) {
  writeSync(1, event + '\n');
  assert.equal(readSync(0, Buffer.alloc(1), 0, 1, null), 1);
}
let observed = false;
const exec = DatabaseSync.prototype.exec;
DatabaseSync.prototype.exec = function(sql) {
  if (observed && sql === 'BEGIN IMMEDIATE') {
    const probe = new DatabaseSync(path);
    try {
      exec.call(probe, 'PRAGMA busy_timeout=0');
      assert.throws(() => exec.call(probe, sql), {errcode: 5}); // SQLITE_BUSY
    } finally { probe.close(); }
    pause('busy');
  }
  return exec.call(this, sql);
};
const result = finishTrackedTurn(path, {
  session:'desk', turn:'first', wire, confirmed:'receipt', clock:()=>100,
  load:()=>pair,
  latest() {
    const pin=pair[1].fingerprint;
    pause(pin);
    observed=true;
    return pin;
  }
});
console.log(JSON.stringify(result));
"""


def _pause(event):
    print(event, flush=True)
    if not sys.stdin.buffer.read(1):
        raise EOFError("parent closed")


def _publish(path, case, pin):
    store = TrackedTurnStore(path)
    transaction = store._transaction

    @contextmanager
    def held():
        with transaction() as db:
            yield db
            if not db.in_transaction or not db.total_changes:
                raise AssertionError("expected an uncommitted publication")
            _pause("written")

    store._transaction = held
    store.publish(case_id=case, revision=2, fingerprint=json.loads(pin))


def _finish(path, wire):
    store = TrackedTurnStore(path, clock=lambda: 100)
    transaction = store._transaction
    observed = False

    def latest():
        nonlocal observed
        pin = _B["fingerprint"]
        _pause(pin)
        observed = True
        return pin

    @contextmanager
    def checked():
        if observed:
            with closing(sqlite3.connect(path, timeout=0)) as probe:
                try:
                    probe.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                        raise
                else:
                    raise AssertionError("expected the publisher to own the write lock")
            _pause("busy")
        with transaction() as db:
            yield db

    store._transaction = checked
    result = store.finish(wire, **_KEY, confirmed="receipt", load=lambda: (_A, _B), latest=latest)
    print(canonical(result))


class TrackedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.reader = self.enterContext(ThreadPoolExecutor(max_workers=1))

    def start(self, *cmd):
        child = subprocess.Popen(cmd, cwd=_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

        def cleanup():
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)
            child.stdin.close()
            child.stdout.close()

        self.addCleanup(cleanup)
        return child

    def event(self, child):
        return self.reader.submit(child.stdout.readline).result(timeout=15).decode().strip()

    def resume(self, child):
        child.stdin.write(b".")
        child.stdin.flush()

    def interleave(self, runtime, case, pin, outcome, *, crash=False):
        path = self.root / f"{case}-{pin}-{crash}.db"
        store = TrackedTurnStore.create(path, clock=lambda: 100)
        store.publish(case_id="parcel", revision=1, fingerprint=_B["fingerprint"])
        question = store.issue(
            **_KEY,
            case_id="parcel",
            revision=1,
            baseline=_A["fingerprint"],
            observed=_B["fingerprint"],
            grant="both",
            mode="direct",
            anchor="receipt",
            expires_at=200,
        )
        wire = canonical(clarification_reply(question, "receipt"))
        if runtime == "python":
            worker = self.start(sys.executable, __file__, "--finish", path, wire)
        else:
            worker = self.start(
                runtime,
                "--no-warnings",
                "--input-type=module",
                "-e",
                _JS,
                path,
                wire,
                canonical([_A, _B]),
            )
        self.assertEqual(self.event(worker), _B["fingerprint"])
        self.assertEqual(store.status(**_KEY)["state"], "claimed")
        publisher = self.start(sys.executable, __file__, "--publish", path, case, canonical(pin))
        self.assertEqual(self.event(publisher), "written")
        self.resume(worker)
        self.assertEqual(self.event(worker), "busy")
        if crash:
            publisher.kill()
            self.assertNotEqual(publisher.wait(timeout=10), 0)
        else:
            self.resume(publisher)
            self.assertEqual(publisher.wait(timeout=10), 0)
        self.resume(worker)
        answer = {"receipt_current": True} if outcome == "answered" else None
        self.assertEqual(json.loads(self.event(worker)), dict(outcome=outcome, answer=answer))
        self.assertEqual(worker.wait(timeout=10), 0)
        self.assertEqual(worker.stdout.read(), b"")
        db = TrackedTurnStore(path, clock=lambda: 100)
        if not crash:
            self.assertEqual(db.head(case_id=case), dict(case=case, revision=2, fingerprint=pin))
        if crash or case != "parcel":
            self.assertEqual(db.head(case_id="parcel")["revision"], 1)
        state = db.status(**_KEY)
        self.assertEqual((state["state"], state["revision"]), (outcome, 1))
        with self.assertRaisesRegex(WireError, "consumed"):
            db.finish(wire, **_KEY, confirmed="receipt", load=self.fail, latest=self.fail)

    def schedules(self, runtime):
        self.assertEqual(_A["receipt"], _B["receipt"])
        self.assertNotEqual(_A["receipt"], _C["receipt"])
        self.assertEqual(_B["status"], _C["status"])
        for case, pin, outcome, crash in [
            ("parcel", _C["fingerprint"], "superseded", False),
            ("parcel", _B["fingerprint"], "superseded", False),
            ("parcel", None, "unavailable", False),
            ("unrelated", _C["fingerprint"], "answered", False),
            ("parcel", _C["fingerprint"], "answered", True),
        ]:
            with self.subTest(case=case, pin=pin, outcome=outcome):
                self.interleave(runtime, case, pin, outcome, crash=crash)

    def test_python_waits_for_publication(self):
        self.schedules("python")

    def test_node_waits_for_publication(self):
        node = shutil.which("node")
        if (
            not node
            or subprocess.run(
                [node, "--input-type=module", "-e", "import 'node:sqlite'"],
                capture_output=True,
                timeout=10,
            ).returncode
        ):
            self.skipTest("requires node:sqlite")
        self.schedules(node)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--publish"]:
        _publish(*sys.argv[2:])
    elif sys.argv[1:2] == ["--finish"]:
        _finish(*sys.argv[2:])
    else:
        unittest.main()
