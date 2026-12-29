"""A retained source must match a fresh journal or refuse without exposing evidence."""

import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import premisewire as pw


class ReplicaObserverTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "private #1%3F.db"
        self.policy = pw.Policy("export", {"qa": ("east.pass",), "audit": ("east.pass",)}, ())
        self.source = pw.Replica(self.path, self.policy)
        self.empty = self.source.journal("desk")

    def refused(self):
        return self.assertRaisesRegex(pw.WireError, r"^Replica observation unavailable\.$")

    def reject_open(self, source, receiver, pin):
        with self.refused(), pw.observe_replica(source, receiver, opening=pin):
            self.fail("untrusted opening")

    def sql(self, statement):
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            return db.execute(statement).fetchall()

    def publish(self):
        self.source.record("qa", "assert", "east.pass", "Private export result.")
        return self.source.journal("desk")

    def test_exact_opening_required_even_for_valid_earlier_pin(self):
        current = self.publish()
        for pin in (None, False, "bad", current.snapshot, self.empty.pin, current.pin.encode()):
            with self.subTest(pin=pin):
                self.reject_open(self.source, "desk", pin)
        self.reject_open(self.source, "other", current.pin)
        self.reject_open(self.source, None, current.pin)
        self.reject_open(None, "desk", current.pin)
        with pw.observe_replica(self.source, "desk", opening=current.pin) as observer:
            self.assertEqual(observer.pin(), current.pin)

    def test_one_validation_per_observed_version_in_both_journal_modes(self):
        for mode in ("delete", "wal"):
            with self.subTest(mode=mode):
                self.assertEqual(self.sql("PRAGMA journal_mode=" + mode), [(mode,)])
                writer = pw.Replica(self.path, self.policy)
                first = self.publish()
                with (
                    patch.object(self.source, "_load", wraps=self.source._load) as load,
                    pw.observe_replica(self.source, "desk", opening=first.pin) as observer,
                ):
                    self.assertEqual(observer.pin(), first.pin)
                    self.assertEqual(observer.fetch(first.pin, first.pin), first.update(first.pin))
                    self.assertEqual(load.call_count, 1)
                    writer.record("audit", "assert", "east.pass", "Also passed.")
                    second = writer.journal("desk")
                    trace = second.visibility("east.pass", since=first.pin)
                    self.assertEqual((trace["before"], trace["after"]), ("supported", "supported"))
                    self.assertNotEqual(first.pin, second.pin)
                    self.assertEqual(observer.pin(), second.pin)
                    frame = observer.fetch(first.pin, second.pin)
                    self.assertEqual(frame, second.update(first.pin))
                    self.assertEqual(first.apply(frame, target=second.pin).events, second.events)
                    self.assertEqual(observer.pin(), second.pin)
                    self.assertEqual(load.call_count, 2)

    def test_invalid_request_or_stale_target_does_not_poison_current_reads(self):
        opening = self.empty.pin
        with pw.observe_replica(self.source, "desk", opening=opening) as observer:
            current = self.publish()
            other = self.source.journal("other").pin
            for saved, target in (
                (opening, opening),
                (None, current.pin),
                (False, current.pin),
                (other, current.pin),
                (opening, other),
                (opening, "invalid"),
            ):
                with self.subTest(saved=saved, target=target), self.refused():
                    observer.fetch(saved, target)
            self.assertEqual(observer.fetch(opening, current.pin), current.update(opening))

    def test_wrong_thread_process_and_closed_handle(self):
        pin = self.empty.pin
        with pw.observe_replica(self.source, "desk", opening=pin) as observer:
            with ThreadPoolExecutor(max_workers=1) as pool, self.refused():
                pool.submit(observer.pin).result(timeout=10)
            with patch.object(os, "getpid", return_value=-1), self.refused():
                observer.fetch(pin, pin)
            self.assertEqual(observer.pin(), pin)
        with self.refused():
            observer.pin()
        with self.refused():
            observer.fetch(pin, pin)
        current = self.publish()
        with pw.observe_replica(self.source, "desk", opening=current.pin) as reopened:
            self.assertEqual(reopened.pin(), current.pin)

    def test_retained_transaction_or_closed_connection_cannot_serve_cached_pin(self):
        pin = self.empty.pin
        with pw.observe_replica(self.source, "desk", opening=pin) as observer:
            observer._db.execute("BEGIN")
            with self.refused():
                observer.pin()
            observer._db.rollback()
            self.assertEqual(observer.pin(), pin)
            observer._db.close()
            with self.refused():
                observer.pin()
            with self.refused():
                observer.fetch(pin, pin)
        with pw.observe_replica(self.source, "desk", opening=pin) as reopened:
            self.assertEqual(reopened.pin(), pin)

    def test_caller_exception_survives_context_exit(self):
        with (
            self.assertRaisesRegex(OSError, "caller"),
            pw.observe_replica(self.source, "desk", opening=self.empty.pin),
        ):
            raise OSError("caller")

    def test_missing_file_never_recreated(self):
        self.path.unlink()
        self.reject_open(self.source, "desk", self.empty.pin)
        self.assertFalse(self.path.exists())

    def test_same_content_replacement_cannot_reuse_old_connection(self):
        link = self.root / "active"
        other = self.root / "copy"
        pw.Replica(other, self.policy)
        try:
            link.symlink_to(self.path)
        except OSError as exc:
            self.skipTest(str(exc))
        source = pw.Replica(link, self.policy)
        with pw.observe_replica(source, "desk", opening=self.empty.pin) as observer:
            link.unlink()
            with self.refused():
                observer.pin()
            link.symlink_to(other)
            with self.refused():
                observer.pin()

    def test_source_path_and_policy_must_remain_bound(self):
        with pw.observe_replica(self.source, "desk", opening=self.empty.pin) as observer:
            self.source.path = self.root / "different"
            with self.refused():
                observer.pin()
        self.source.path = self.path
        with pw.observe_replica(self.source, "desk", opening=self.empty.pin) as observer:
            self.policy.sources["qa"] = ("east.pass", "west.pass")
            with self.refused():
                observer.fetch(self.empty.pin, self.empty.pin)

    def test_checked_prefix_cannot_disappear(self):
        with pw.observe_replica(self.source, "desk", opening=self.empty.pin) as observer:
            current = self.publish()
            self.assertEqual(observer.pin(), current.pin)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM pw_commits")
                db.execute("DELETE FROM pw_events")
            self.assertEqual(self.source.journal("desk").pin, self.empty.pin)
            with self.refused():
                observer.pin()

    def test_regrouping_preserves_snapshot_but_invalidates_checked_pin(self):
        self.publish()
        current = self.publish()
        with pw.observe_replica(self.source, "desk", opening=current.pin) as observer:
            self.sql("DELETE FROM pw_commits")
            changed = self.source.journal("desk")
            self.assertEqual(changed.snapshot, current.snapshot)
            self.assertNotEqual(changed.pin, current.pin)
            with self.refused():
                observer.fetch(self.empty.pin, changed.pin)

    def test_corrupt_publication_cannot_fall_back_to_cached_answer(self):
        current = self.publish()
        with pw.observe_replica(self.source, "desk", opening=current.pin) as observer:
            self.sql("UPDATE pw_commits SET checksum=zeroblob(32)")
            with self.refused():
                observer.pin()
            with self.refused():
                observer.fetch(self.empty.pin, current.pin)
        self.reject_open(self.source, "desk", current.pin)
