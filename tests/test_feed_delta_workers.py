"""Run the full-feed process schedules with suffixes from an older acknowledgement."""

import os
import sqlite3
import sys
import unittest
from contextlib import closing, contextmanager

from premisewire import WireError, canonical
from premisewire.observer import NeedFullFeed, RunObserver, feed_delta
from premisewire.tracked import TrackedTurnStore

if __package__:
    from . import test_observer_workers as workers
else:
    import test_observer_workers as workers

_CASE = workers._CASE
_FIRST = workers._feed(workers._A)


def _publish(path, mode, base, delta, expected):
    observer = RunObserver(path)
    transaction = observer._store._transaction

    @contextmanager
    def instrument():
        if mode == "contender":
            # The suffix was reconstructed outside the lock. Prove that the other
            # writer still holds it before we check the committed receiver prefix.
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
                    raise AssertionError("expected a pending suffix publication")
                workers._pause("written")

    observer._store._transaction = instrument
    try:
        result = observer.apply_delta(delta, base=base, case_id=_CASE, expected=expected)
        outcome = result["outcome"]
    except NeedFullFeed:
        outcome = "need-full"
    except WireError as exc:
        if mode != "contender" or "conflicting run history" not in str(exc):
            raise
        outcome = "rejected"
    if mode == "drop":
        os._exit(72)
    print(outcome)


class DeltaWorkers(workers.ObserverWorkers):
    """Reuse both worker runtimes, fork races, crash recovery and dropped replies.

    Bootstrap each store once. Even when a newer head commits, every subsequent
    delivery in the inherited tests uses the original revision-one checkpoint.
    """

    def setUp(self):
        super().setUp()
        self.acks = {}

    def apply(self, path, packet):
        observer = RunObserver(path)
        if path not in self.acks:
            initial = observer.apply(_FIRST, case_id=_CASE, expected=_FIRST["digest"])
            self.acks[path] = observer.head(case_id=_CASE)
            if packet == _FIRST:
                return initial["outcome"]
        delta = feed_delta(packet, since=self.acks[path])
        result = observer.apply_delta(delta, base=_FIRST, case_id=_CASE, expected=packet["digest"])
        return result["outcome"]

    def publish(self, path, mode, packet, *, cache=_FIRST, since=None):
        delta = feed_delta(packet, since=self.acks[path] if since is None else since)
        return self.start(
            sys.executable,
            __file__,
            "--publish",
            path,
            mode,
            canonical(cache),
            canonical(delta),
            packet["digest"],
        )

    def test_queued_suffix_requires_a_committed_base_even_with_intact_cache(self):
        # A surviving cache and acknowledgement cover AB. The receiver was
        # restored at A. A second publisher is repairing B when C arrives.
        cached = workers._feed(workers._A, workers._B)
        target = workers._feed(workers._A, workers._B, workers._C)
        original = self.root / "original.db"
        TrackedTurnStore.create(original)
        self.assertEqual(self.apply(original, cached), "advanced")
        ack = RunObserver(original).head(case_id=_CASE)

        for crash in (False, True):
            with self.subTest(crash=crash):
                path = self.root / f"restored-{crash}.db"
                TrackedTurnStore.create(path)
                self.assertEqual(self.apply(path, _FIRST), "advanced")
                owner = self.publish(path, "hold", cached)
                self.assertEqual(self.event(owner), "written")
                peer = self.publish(path, "contender", target, cache=cached, since=ack)
                self.assertEqual(self.event(peer), "busy")
                if crash:
                    owner.kill()
                    self.assertNotEqual(owner.wait(timeout=10), 0)
                    self.assertEqual(self.result(peer), "need-full")
                    self.assertEqual(RunObserver(path).head(case_id=_CASE), self.acks[path])
                    full = RunObserver(path).apply(target, case_id=_CASE, expected=target["digest"])
                    self.assertEqual(full["outcome"], "advanced")
                else:
                    self.resume(owner)
                    self.assertEqual(self.result(owner), "advanced")
                    self.assertEqual(self.result(peer), "advanced")
                self.assertEqual(self.apply(path, target), "duplicate")
                self.assertEqual(
                    RunObserver(path).head(case_id=_CASE),
                    dict(
                        case=_CASE,
                        revision=3,
                        fingerprint=workers._C["fingerprint"],
                        digest=target["digest"],
                    ),
                )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--publish"]:
        _publish(*sys.argv[2:])
    else:
        unittest.main()
