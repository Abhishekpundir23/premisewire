"""Serialize competing capture prefixes and check the effects on in-flight answers."""

import json
import os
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
from premisewire.observer import RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.tracked import TrackedTurnStore

_ROOT = Path(__file__).resolve().parents[1]
_CASE = "parcel"
_KEY = dict(session="desk", turn="first")
_cases = {c["id"]: c for c in demo_plan()["cases"]}
_A, _B = (_cases["run-02-1"][side] for side in ("before", "after"))
_C = _cases["run-02-2"]["after"]

_JS = r"""
import {readSync, writeSync} from 'node:fs';
import {finishTrackedTurn} from './integrations/node/turns.mjs';
const [path, wire, captures] = process.argv.slice(1);
const pair = JSON.parse(captures);
const result = finishTrackedTurn(path, {
  session: 'desk', turn: 'first', confirmed: 'receipt', clock: () => 100, wire,
  load: () => pair,
  latest() {
    const pin = pair[1].fingerprint;
    writeSync(1, pin + '\n');
    if (!readSync(0, Buffer.alloc(1), 0, 1, null)) throw Error('parent closed');
    return pin;
  }
});
console.log(JSON.stringify(result));
"""


def _feed(*samples):
    return build_feed(case_id=_CASE, samples=list(samples))


def _pause(event):
    print(event, flush=True)
    if not sys.stdin.buffer.read(1):
        raise EOFError("parent closed")


def _publish(path, mode, expected, packet):
    observer = RunObserver(path)
    transaction = observer._store._transaction

    @contextmanager
    def instrument():
        if mode == "contender":
            # Prove the other process owns the writer lock before trying to publish.
            with closing(sqlite3.connect(path, timeout=0)) as probe:
                try:
                    probe.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                        raise
                else:
                    raise AssertionError("expected an active publisher")
            print("busy", flush=True)
        with transaction() as db:
            yield db
            if mode == "hold":
                if not db.in_transaction or not db.total_changes:
                    raise AssertionError("expected an uncommitted publication")
                _pause("written")

    observer._store._transaction = instrument
    try:
        outcome = observer.apply(packet, case_id=_CASE, expected=expected)["outcome"]
    except WireError as exc:
        if mode != "contender" or "conflicting run history" not in str(exc):
            raise
        outcome = "rejected"
    if mode == "drop":
        os._exit(72)
    print(outcome)


def _finish(path, wire):
    def latest():
        pin = _B["fingerprint"]
        _pause(pin)
        return pin

    result = TrackedTurnStore(path, clock=lambda: 100).finish(
        wire, **_KEY, confirmed="receipt", load=lambda: (_A, _B), latest=latest
    )
    print(canonical(result))


class ObserverWorkers(unittest.TestCase):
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

    def result(self, child):
        value = self.event(child)
        self.assertEqual(child.wait(timeout=10), 0)
        self.assertEqual(child.stdout.read(), b"")
        return value

    def publish(self, path, mode, packet):
        return self.start(
            sys.executable, __file__, "--publish", path, mode, packet["digest"], canonical(packet)
        )

    def apply(self, path, packet):
        return RunObserver(path).apply(packet, case_id=_CASE, expected=packet["digest"])["outcome"]

    def test_contenders_recheck_history_under_the_writer_lock(self):
        # The fork has the same length and final capture as the winner.
        winner = _feed(_A, _B, _C)
        for other, outcome in (
            (_feed(_A, _B), "delayed"),
            (winner, "duplicate"),
            (_feed(_A, None, _C), "rejected"),
            (_feed(_A, _B, _C, None), "advanced"),
        ):
            with self.subTest(outcome=outcome):
                path = self.root / f"{outcome}.db"
                TrackedTurnStore.create(path)
                self.apply(path, _feed(_A))
                owner = self.publish(path, "hold", winner)
                self.assertEqual(self.event(owner), "written")
                peer = self.publish(path, "contender", other)
                self.assertEqual(self.event(peer), "busy")
                self.resume(owner)
                self.assertEqual(self.result(owner), "advanced")
                self.assertEqual(self.result(peer), outcome)
                final = other if outcome == "advanced" else winner
                self.assertEqual(self.apply(path, final), "duplicate")
                self.assertEqual(self.apply(path, _feed(_A, _B)), "delayed")
                with self.assertRaisesRegex(WireError, "conflicting run history"):
                    self.apply(path, _feed(_A, None))
                self.assertEqual(
                    RunObserver(path).head(case_id=_CASE),
                    dict(
                        case=_CASE,
                        revision=len(final["samples"]),
                        fingerprint=None if outcome == "advanced" else _C["fingerprint"],
                        digest=final["digest"],
                    ),
                )

    def test_crash_rolls_back_both_records_but_lost_ack_preserves_both(self):
        path = self.root / "crash.db"
        TrackedTurnStore.create(path)
        self.apply(path, _feed(_A))
        owner = self.publish(path, "hold", _feed(_A, _B))
        self.assertEqual(self.event(owner), "written")
        owner.kill()
        self.assertNotEqual(owner.wait(timeout=10), 0)
        self.assertEqual(self.apply(path, _feed(_A)), "duplicate")
        outage = _feed(_A, None)
        lost = self.publish(path, "drop", outage)
        self.assertEqual(lost.wait(timeout=15), 72)
        self.assertEqual(self.apply(path, outage), "duplicate")
        with self.assertRaises(WireError):
            self.apply(path, _feed(_A, _B))
        self.assertEqual(
            TrackedTurnStore(path).head(case_id=_CASE),
            dict(case=_CASE, revision=2, fingerprint=None),
        )
        self.assertEqual(self.apply(path, _feed(_A, None, _B)), "advanced")

    def schedules(self, node=None):
        opening = _feed(_A, _B)
        for label, update, state in (
            ("older", _feed(_A), "answered"),
            ("rerun", _feed(_A, _B, _C), "superseded"),
            ("outage", _feed(_A, _B, None), "unavailable"),
            ("restored", _feed(_A, _B, None, _B), "superseded"),
        ):
            with self.subTest(label=label):
                path = self.root / f"{label}.db"
                store = TrackedTurnStore.create(path, clock=lambda: 100)
                self.apply(path, opening)
                question = store.issue(
                    **_KEY,
                    case_id=_CASE,
                    revision=2,
                    baseline=_A["fingerprint"],
                    observed=_B["fingerprint"],
                    grant="both",
                    mode="direct",
                    anchor="receipt",
                    expires_at=200,
                )
                wire = canonical(clarification_reply(question, "receipt"))
                if node:
                    child = self.start(
                        node,
                        "--no-warnings",
                        "--input-type=module",
                        "-e",
                        _JS,
                        path,
                        wire,
                        canonical([_A, _B]),
                    )
                else:
                    child = self.start(sys.executable, __file__, "--finish", path, wire)
                self.assertEqual(self.event(child), _B["fingerprint"])
                self.assertEqual(store.status(**_KEY)["state"], "claimed")
                self.assertEqual(
                    self.apply(path, update), "delayed" if label == "older" else "advanced"
                )
                self.resume(child)
                answer = {"receipt_current": True} if state == "answered" else None
                self.assertEqual(json.loads(self.result(child)), dict(outcome=state, answer=answer))
                saved = TrackedTurnStore(path).status(**_KEY)
                self.assertEqual((saved["state"], saved["revision"]), (state, 2))
                self.assertEqual(saved["published_revision"], max(2, len(update["samples"])))

    def test_python_waiting_for_the_current_pin(self):
        self.schedules()

    def test_node_waiting_for_the_current_pin(self):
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
