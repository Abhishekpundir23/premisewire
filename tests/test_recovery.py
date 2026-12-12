"""Durable peer progress under lost messages, retries, restarts and overlapping commits."""

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from premisewire import Replica, WireError, cursor, digest, pack, parse

_POLICY, _ = parse("wire 1 replay\nsource ci tests.pass\nsource qa tests.pass")
_PEER = "Desk_2.west-1"


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sender = self.open_replica("sender")
        self.receiver = self.open_replica("receiver")

    def open_replica(self, name):
        return Replica(self.root / f"{name}.sqlite", _POLICY)

    def assert_delivery(self, frame, packet):
        self.assertIsInstance(frame, bytes)
        self.assertEqual(frame[:4], b"PWD1")
        self.assertEqual(len(frame[4:20]), 16)
        self.assertEqual(frame[20:], packet)

    def test_lost_frame_then_lost_ack_survive_restart(self):
        self.assertIsNone(self.sender.prepare(_PEER))
        self.sender.record("ci", "assert", "tests.pass", "Build 42")
        frame = self.sender.prepare(_PEER)
        self.assert_delivery(frame, pack(_POLICY, self.sender.snapshot()))
        self.assertEqual(self.open_replica("sender").prepare(_PEER), frame)
        ack = self.receiver.receive_ack(frame, writers={"ci"})
        self.assertEqual(ack, sha256(frame).digest())
        self.assertFalse(self.sender.confirm(_PEER, sha256(frame[20:]).digest()))

        sender = self.open_replica("sender")
        receiver = self.open_replica("receiver")
        self.assertEqual(receiver.snapshot(), sender.snapshot())
        retry = sender.prepare(_PEER)
        self.assertEqual(retry, frame)
        self.assertEqual(receiver.receive_ack(retry, writers={"ci"}), ack)
        self.assertEqual(len(receiver.snapshot()), 1)
        self.assertIs(self.open_replica("sender").confirm(_PEER, ack), True)
        self.assertIs(self.open_replica("sender").confirm(_PEER, ack), False)
        self.assertIsNone(self.open_replica("sender").prepare(_PEER))

    def test_explicit_empty_full_delivery_survives_equal_cursors(self):
        full = self.sender.prepare(_PEER, full=True)
        self.assert_delivery(full, pack(_POLICY, ()))
        sender = self.open_replica("sender")
        self.assertEqual(sender.prepare(_PEER), full)
        self.assertTrue(sender.confirm(_PEER, self.receiver.receive_ack(full, writers=())))
        self.assertIsNone(sender.prepare(_PEER))

    def test_sqlite_backup_alone_restores_pending_and_confirmed_peers(self):
        self.sender.record("qa", "assert", "tests.pass", "Run 1")
        frame = self.sender.prepare(_PEER)
        pending = self.sender.prepare("pending")
        self.assert_delivery(pending, frame[20:])
        self.assertNotEqual(pending[4:20], frame[4:20])
        ack = self.receiver.receive_ack(frame, writers={"qa"})
        pending_ack = self.open_replica("pending").receive_ack(pending, writers={"qa"})
        self.assertFalse(self.sender.confirm(_PEER, pending_ack))
        self.assertFalse(self.sender.confirm("pending", ack))
        self.assertTrue(self.sender.confirm(_PEER, ack))
        with (
            closing(sqlite3.connect(self.sender.path)) as original,
            closing(sqlite3.connect(self.root / "backup.sqlite")) as copy,
        ):
            original.backup(copy)
        restored = self.open_replica("backup")
        self.assertIsNone(restored.prepare(_PEER))
        self.assertEqual(restored.prepare("pending"), pending)
        self.assertTrue(restored.confirm("pending", pending_ack))
        self.assertIsNone(restored.prepare("pending"))
        self.assertTrue(self.sender.confirm("pending", pending_ack))

    def test_late_ack_for_superseded_frame_and_independent_peers(self):
        self.sender.record("ci", "assert", "tests.pass", "Build 42")
        old = self.sender.prepare(_PEER)
        ack = self.receiver.receive_ack(old, writers={"ci"})
        self.assertIs(self.sender.confirm("unknown", ack), False)
        peer2 = self.open_replica("second")
        old_second = self.sender.prepare("second")
        late_ack = peer2.receive_ack(old_second, writers={"ci"})
        self.assertTrue(self.sender.confirm(_PEER, ack))
        prefix = cursor(_POLICY, self.sender.snapshot())

        self.sender.record("qa", "assert", "!tests.pass", "Regression")
        delta = self.sender.prepare(_PEER)
        replacement = self.sender.prepare("second")
        self.assert_delivery(delta, pack(_POLICY, self.sender.snapshot(), prefix))
        self.assert_delivery(replacement, pack(_POLICY, self.sender.snapshot()))
        self.assertNotEqual(replacement[4:20], old_second[4:20])
        self.assertNotEqual(delta[4:20], old[4:20])
        self.assertFalse(self.sender.confirm("second", late_ack))
        self.assertFalse(self.sender.confirm("second", sha256(delta).digest()))
        self.assertTrue(
            self.sender.confirm(_PEER, self.receiver.receive_ack(delta, writers={"qa"}))
        )
        self.assertIsNone(self.sender.prepare(_PEER))
        self.assertEqual(self.open_replica("sender").prepare("second"), replacement)
        self.assertTrue(
            self.sender.confirm("second", peer2.receive_ack(replacement, writers={"ci", "qa"}))
        )
        self.assertEqual(peer2.snapshot(), self.receiver.snapshot())

    def test_atomic_rejection_of_unauthorized_mixed_frame_and_divergent_history(self):
        self.sender.record("ci", "assert", "tests.pass", "First stream")
        self.sender.record("qa", "assert", "tests.pass", "Second stream")
        frame = self.sender.prepare(_PEER)
        for malformed in (
            b"",
            frame[:19],
            frame[:20],
            frame[20:],
            b"PWD2" + frame[4:],
            frame[:-1],
            frame + b"extra",
            bytearray(frame),
            frame.hex(),
        ):
            with self.assertRaises(WireError):
                self.receiver.receive_ack(malformed, writers={"ci", "qa"})
        for writers in (None, (), ("ci",), ("unknown",)):
            with self.subTest(writers=writers), self.assertRaises(WireError):
                self.receiver.receive_ack(frame, writers=writers)
        self.assertEqual(self.open_replica("receiver").snapshot(), ())

        fork = self.receiver.record("qa", "assert", "!tests.pass", "Different observation")
        with self.assertRaises(WireError):
            self.receiver.receive_ack(frame, writers={"ci", "qa"})
        self.assertEqual(self.open_replica("receiver").snapshot(), (fork,))
        self.assertEqual(self.sender.prepare(_PEER), frame)

    def test_receiver_rollback_then_lost_full_resend(self):
        self.sender.record("ci", "assert", "tests.pass", "Build 42")
        first = self.sender.prepare(_PEER)
        self.assertTrue(
            self.sender.confirm(_PEER, self.receiver.receive_ack(first, writers={"ci"}))
        )
        self.sender.record("ci", "retract", "ci:1", "Stale build")
        delta = self.sender.prepare(_PEER)
        late_ack = self.receiver.receive_ack(delta, writers={"ci"})
        restored = self.open_replica("empty-backup")
        with self.assertRaises(WireError):
            restored.receive_ack(delta, writers={"ci"})
        full = self.sender.prepare(_PEER, full=True)
        self.assert_delivery(full, pack(_POLICY, self.sender.snapshot()))
        sender = self.open_replica("sender")
        self.assertFalse(sender.confirm(_PEER, late_ack))
        self.assertEqual(sender.prepare(_PEER), full)
        self.assertTrue(sender.confirm(_PEER, restored.receive_ack(full, writers={"ci"})))
        self.assertEqual(restored.snapshot(), sender.snapshot())
        self.assertIsNone(sender.prepare(_PEER))

    def test_forced_replays_with_identical_payload_require_fresh_acks(self):
        self.sender.record("ci", "assert", "tests.pass", "Build 42")
        original = self.sender.prepare(_PEER)
        old_ack = self.receiver.receive_ack(original, writers={"ci"})
        self.assertTrue(self.sender.confirm(_PEER, old_ack))
        first = self.sender.prepare(_PEER, full=True)
        self.assertFalse(self.sender.confirm(_PEER, old_ack))
        first_ack = self.receiver.receive_ack(first, writers={"ci"})
        second = self.sender.prepare(_PEER, full=True)
        for frame in (first, second):
            self.assert_delivery(frame, original[20:])
        self.assertEqual(len({f[4:20] for f in (original, first, second)}), 3)

        sender = self.open_replica("sender")
        self.assertFalse(sender.confirm(_PEER, old_ack))
        self.assertFalse(sender.confirm(_PEER, first_ack))
        self.assertEqual(sender.prepare(_PEER), second)
        restored = self.open_replica("restored")
        self.assertTrue(sender.confirm(_PEER, restored.receive_ack(second, writers={"ci"})))
        self.assertEqual(restored.snapshot(), sender.snapshot())
        self.assertIsNone(sender.prepare(_PEER))

    def test_simultaneous_confirms_and_new_commit_only_ack_the_prepared_prefix(self):
        self.sender.record("qa", "assert", "tests.pass", "Original")
        before = self.sender.snapshot()
        ack = self.receiver.receive_ack(self.sender.prepare(_PEER), writers={"qa"})
        barrier = Barrier(3)

        def commit(i):
            replica = self.open_replica("sender")
            barrier.wait(timeout=10)
            if i == 2:
                return replica.record("ci", "assert", "tests.pass", "Concurrent addition")
            return replica.confirm(_PEER, ack)

        with ThreadPoolExecutor(max_workers=3) as pool:
            first, second, added = pool.map(commit, range(3))
        self.assertCountEqual([first, second], [True, False])
        delta = self.sender.prepare(_PEER)
        self.assert_delivery(delta, pack(_POLICY, (*before, added), cursor(_POLICY, before)))
        self.assertTrue(
            self.sender.confirm(_PEER, self.receiver.receive_ack(delta, writers={"ci"}))
        )
        self.assertEqual(
            digest(_POLICY, self.receiver.snapshot()), digest(_POLICY, (*before, added))
        )

    def test_independent_writers_converge_during_concurrent_duplicate_delivery(self):
        sources = {"ci": self.sender, "qa": self.open_replica("qa")}
        for agent, value in [("ci", "tests.pass"), ("qa", "!tests.pass")]:
            sources[agent].record(agent, "assert", value, f"{agent} report")
        frames = {name: writer.prepare(_PEER) for name, writer in sources.items()}
        barrier = Barrier(4)

        def send(name):
            receiver = self.open_replica("receiver")
            barrier.wait(timeout=10)
            ack = receiver.receive_ack(frames[name], writers=[name])
            return name, sources[name].confirm(_PEER, ack)

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(send, ["ci", "qa", "qa", "ci"]))
        self.assertCountEqual(results, [(a, v) for a in sources for v in (True, False)])
        required = {
            k: tip
            for source in sources.values()
            for k, tip in cursor(_POLICY, source.snapshot()).items()
        }
        events = self.receiver.snapshot(require=required)
        self.assertEqual(len(events), 2)
        self.assertEqual({e.id for e in events}, {"ci:1", "qa:1"})

    def test_exact_retry_during_continuous_writes(self):
        self.assertIsNone(self.sender.retry(_PEER))
        self.sender.record("ci", "assert", "tests.pass", "Before checkpoint")
        first = self.sender.prepare(_PEER)
        self.sender.confirm(_PEER, self.receiver.receive_ack(first, writers={"ci"}))
        self.sender.record("qa", "assert", "!tests.pass", "Initial failure")
        self.sender.record("ci", "retract", "ci:1", "Recheck")
        pending = self.sender.prepare(_PEER)
        offered = self.sender.snapshot()
        self.sender.record("ci", "assert", "!tests.pass", "Correction")
        self.sender.record("qa", "retract", "qa:1", "Device no longer in scope")
        reopened = self.open_replica("sender")
        self.assertEqual(reopened.retry(_PEER), pending)
        ack = self.receiver.receive_ack(pending, writers={"ci", "qa"})
        self.assertTrue(reopened.confirm(_PEER, ack))
        self.assertIsNone(reopened.retry(_PEER))
        self.assertEqual(digest(_POLICY, self.receiver.snapshot()), digest(_POLICY, offered))
        final = reopened.prepare(_PEER)
        self.assert_delivery(final, pack(_POLICY, reopened.snapshot(), cursor(_POLICY, offered)))
        self.assertTrue(
            reopened.confirm(_PEER, self.receiver.receive_ack(final, writers={"ci", "qa"}))
        )
        self.assertEqual(
            digest(_POLICY, self.receiver.snapshot()), digest(_POLICY, reopened.snapshot())
        )

    def test_read_at_announced_prefix_rejects_stale_or_forked_claims(self):
        self.sender.record("ci", "assert", "tests.pass", "Build 42")
        initial = self.sender.prepare(_PEER)
        self.sender.confirm(_PEER, self.receiver.receive_ack(initial, writers={"ci"}))
        before = self.receiver.snapshot()
        self.sender.record("ci", "retract", "ci:1", "Mislabeled build")
        required = cursor(_POLICY, self.sender.snapshot())
        with self.assertRaisesRegex(WireError, "unavailable prefix for ci"):
            self.receiver.snapshot(require=required)
        self.assertEqual(self.receiver.snapshot(), before)
        self.receiver.receive_ack(self.sender.prepare(_PEER), writers={"ci"})
        self.receiver.record("qa", "assert", "tests.pass", "Independent report")
        self.assertEqual(len(self.receiver.snapshot(require=required)), 3)
        self.assertEqual(len(self.receiver.snapshot(require=cursor(_POLICY, before))), 3)
        fork = self.open_replica("fork")
        fork.record("ci", "assert", "tests.pass", "Independent fork")
        with self.assertRaisesRegex(WireError, "divergent prefix for ci"):
            self.receiver.snapshot(require=cursor(_POLICY, fork.snapshot()))
        for bad in [
            [],
            {"ci": [-1, "a" * 64]},
            {"ci": [True, "a" * 64]},
            {"ci": [1, "x"]},
            {"unknown": [1, "b" * 64]},
        ]:
            with self.assertRaises(WireError):
                self.receiver.snapshot(require=bad)

    def test_peer_and_ack_boundaries_do_not_consume_pending_state(self):
        self.sender.record("ci", "assert", "tests.pass", "Run 1")
        peer = "7" + "x" * 95
        frame = self.sender.prepare(peer)
        ack = sha256(frame).digest()
        with self.assertRaises(WireError):
            self.sender.prepare(peer, full=1)
        for invalid in (None, 7, "", ".peer", "-peer", "_peer", "é", "a/b", "a\n", peer + "x"):
            with self.subTest(peer=invalid):
                with self.assertRaises(WireError):
                    self.sender.prepare(invalid)
                with self.assertRaises(WireError):
                    self.sender.confirm(invalid, ack)
        for invalid in (None, "x" * 32, b"", ack[:-1], ack + b"x"):
            with self.subTest(ack=invalid), self.assertRaises(WireError):
                self.sender.confirm(peer, invalid)
        self.assertFalse(self.sender.confirm(peer, bytes(32)))
        self.assertFalse(self.sender.confirm(peer.upper(), ack))
        self.assertTrue(self.sender.confirm(peer, ack))
