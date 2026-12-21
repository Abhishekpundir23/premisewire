"""Invariants for a retained reviewer, its connection and its next acknowledgment."""

import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import Journal, JournalStore, WireError, parse

POLICY, EVENTS = parse("""wire 1 claims
source packer packed
source desk held
rule allow dispatch <- packed
rule defer !dispatch <- held
packer:1 + packed "Box sealed"
desk:1 + held "Check address"
desk:2 - desk:1 "Confirmed"
""")
STEPS = [dict(kind="commit", events=[e.id]) for e in EVENTS]
EMPTY, START, CHECK, END = [
    Journal(POLICY, "office", EVENTS[:i], boundaries=STEPS[:i]) for i in range(4)
]


class SessionTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "office #1?.db"
        self.store = JournalStore(self.path, POLICY, "office")

    def sql(self, statement):
        with closing(sqlite3.connect(self.path, timeout=0)) as db, db:
            db.execute(statement)

    def test_open_checks_pin_file_policy_and_read_only(self):
        self.store.apply(START.update(), target=START.pin)
        for target in (None, "invalid", CHECK.pin, Journal(POLICY, "another").pin):
            with self.subTest(target=target), self.assertRaises(WireError):
                with self.store.session(target=target):
                    self.fail("untrusted opening")
        reader = JournalStore(self.path, POLICY, "office", read_only=True)
        with self.assertRaisesRegex(WireError, "read-only"):
            with reader.session(target=START.pin):
                self.fail("writable session from read-only store")
        self.sql("UPDATE pw_publications SET payload=zeroblob(8)")
        with self.assertRaises(WireError):
            with self.store.session(target=START.pin):
                self.fail("trusted the header without checking its rows")

    def test_one_scan_then_deltas_and_no_write_on_retry(self):
        with patch.object(self.store, "_read", wraps=self.store._read) as scan:
            with self.store.session(target=EMPTY.pin) as s:
                initial = s.journal
                first = s.apply(START.update(), target=START.pin)
                frame = CHECK.update(START.pin, cached=True)
                saved = s.apply(frame, target=CHECK.pin, cache=EVENTS[:2])
                before = s._db.total_changes
                self.assertIs(s.apply(frame, target=CHECK.pin, cache=EVENTS[:2]), saved)
                self.assertIs(s.apply(CHECK.update(), target=CHECK.pin), saved)
                self.assertEqual(before, s._db.total_changes)
                s.apply(END.update(CHECK.pin), target=END.pin)
                self.assertEqual(
                    [initial.pin, first.pin, saved.pin], [EMPTY.pin, START.pin, CHECK.pin]
                )
                self.assertEqual(s.journal.update(), END.update())
                self.assertEqual(scan.call_count, 1)
        self.assertEqual(self.store.read().update(), END.update())

    def test_foreign_commit_reloads_once_then_reuses(self):
        with patch.object(self.store, "_read", wraps=self.store._read) as scan:
            with self.store.session(target=EMPTY.pin) as s:
                s.apply(START.update(), target=START.pin)
                self.sql("CREATE TABLE unrelated (value INTEGER)")
                s.apply(START.update(), target=START.pin)
                self.assertEqual(scan.call_count, 2)
                s.apply(END.update(START.pin), target=END.pin)
                self.assertEqual(scan.call_count, 2)

    def test_acknowledge_an_intermediate_peer_tip_before_continuing(self):
        self.store.apply(START.update(), target=START.pin)
        with self.store.session(target=START.pin) as s:
            self.store.apply(CHECK.update(START.pin), target=CHECK.pin)
            with self.assertRaises(WireError):
                s.apply(CHECK.update(), target=CHECK.pin)
            with self.assertRaises(WireError):
                s.apply(END.update(START.pin), target=END.pin)
            self.assertEqual(s.journal.pin, START.pin)
            self.assertEqual(self.store.read().pin, CHECK.pin)
            s.apply(CHECK.update(START.pin), target=CHECK.pin)
            self.assertEqual(s.apply(CHECK.update(), target=CHECK.pin).pin, CHECK.pin)
            s.apply(END.update(CHECK.pin), target=END.pin)
        self.assertEqual(self.store.read().pin, END.pin)

    def test_missing_version_falls_back_to_full_validation(self):
        with (
            patch("premisewire.journal_store._version", return_value=None),
            patch.object(self.store, "_read", wraps=self.store._read) as scan,
            self.store.session(target=EMPTY.pin) as s,
        ):
            s.apply(START.update(), target=START.pin)
            s.apply(START.update(), target=START.pin)
            self.assertEqual(scan.call_count, 3)
            self.sql("DELETE FROM pw_publications")
            with self.assertRaises(WireError):
                s.apply(START.update(), target=START.pin)

    def test_invalid_updates_leave_session_and_database_usable(self):
        self.store.apply(START.update(), target=START.pin)
        with self.store.session(target=START.pin) as s:
            frame = END.update(START.pin)
            cached = END.update(START.pin, cached=True)
            for data, target, cache in (
                (frame, "invalid", None),
                (frame, CHECK.pin, None),
                (frame[:-1], END.pin, None),
                (END.update(), END.pin, None),
                (cached, END.pin, EVENTS[:-1]),
                (cached, END.pin, None),
            ):
                with self.assertRaises(WireError):
                    s.apply(data, target=target, cache=cache)
                self.assertEqual(s.journal.pin, START.pin)
                self.assertEqual(self.store.read().pin, START.pin)
            s.apply(frame, target=END.pin)
            with self.assertRaises(WireError):
                s.apply(frame[:-1], target=END.pin)
            self.assertEqual(s.apply(frame, target=END.pin).pin, END.pin)

    def test_trigger_writes_through_this_connection_roll_back(self):
        self.store.apply(START.update(), target=START.pin)
        self.sql(
            "CREATE TRIGGER side_effect AFTER UPDATE ON pw_journal BEGIN "
            "UPDATE pw_publications SET payload=zeroblob(8) WHERE ordinal=1; END"
        )
        with self.store.session(target=START.pin) as s:
            for writer in (s, self.store):
                with self.assertRaisesRegex(WireError, "additional"):
                    writer.apply(END.update(START.pin), target=END.pin)
                self.assertEqual(s.journal.pin, START.pin)
                self.assertEqual(self.store.read().update(), START.update())
            self.sql("DROP TRIGGER side_effect")
            s.apply(END.update(START.pin), target=END.pin)
        self.assertEqual(self.store.read().pin, END.pin)

    def test_failed_commit_keeps_old_journal_and_forces_recheck(self):
        # A separate reader permits BEGIN IMMEDIATE but prevents COMMIT
        # in rollback mode. Only release the reader after commit fails.
        self.sql("PRAGMA journal_mode=DELETE")
        with (
            patch.object(self.store, "_read", wraps=self.store._read) as scan,
            self.store.session(target=EMPTY.pin) as s,
        ):
            s._db.execute("PRAGMA busy_timeout=0")
            with closing(sqlite3.connect(self.path)) as reader:
                reader.execute("BEGIN")
                reader.execute("SELECT * FROM pw_journal").fetchall()
                with self.assertRaisesRegex(WireError, "locked"):
                    s.apply(START.update(), target=START.pin)
            self.assertEqual(s.journal.pin, EMPTY.pin)
            self.assertEqual(scan.call_count, 1)
            self.assertEqual(self.store.read().pin, EMPTY.pin)
            s.apply(START.update(), target=START.pin)
            self.assertEqual(scan.call_count, 3)
        self.assertEqual(self.store.read().pin, START.pin)

    def test_thread_process_context_and_missing_path_guards(self):
        with self.store.session(target=EMPTY.pin) as s:
            with ThreadPoolExecutor(max_workers=1) as pool:
                with self.assertRaises(WireError):
                    pool.submit(s.apply, START.update(), target=START.pin).result(timeout=10)
            with patch("premisewire.journal_store.os.getpid", return_value=-1):
                with self.assertRaises(WireError):
                    s.apply(START.update(), target=START.pin)
            s.apply(START.update(), target=START.pin)
        self.assertEqual(s.journal.pin, START.pin)
        with self.assertRaises(WireError):
            s.apply(END.update(START.pin), target=END.pin)
        os.remove(self.path)
        with self.assertRaises(WireError):
            with self.store.session(target=EMPTY.pin):
                self.fail("recreated missing database")
        self.assertFalse(self.path.exists())

    def test_path_retargeting_is_refused(self):
        # Swap a link between deliveries without renaming either SQLite file.
        link = self.path.with_name("latest")
        other = self.path.with_name("other")
        JournalStore(other, POLICY, "office")
        try:
            link.symlink_to(self.path)
        except OSError as exc:
            self.skipTest(str(exc))
        store = JournalStore(link, POLICY, "office")
        with store.session(target=EMPTY.pin) as s:
            link.unlink()
            link.symlink_to(other)
            with self.assertRaisesRegex(WireError, "replaced"):
                s.apply(START.update(), target=START.pin)
        for path in (self.path, other):
            self.assertEqual(JournalStore(path, POLICY, "office").read().pin, EMPTY.pin)
