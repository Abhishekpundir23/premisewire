"""A single winner across racing restarts and both sides of a transaction."""

import os
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from premisewire import Journal, JournalStore, Replica, Watch, WireError, pack, parse

SOURCE = """wire 1 queue
source qa passed
source ci passed
qa:1 + passed "Approved."
ci:1 + !passed "New failure."
ci:2 - ci:1 "Wrong branch."
"""
POLICY, EVENTS = parse(SOURCE)
CUTS = [dict(kind="commit", events=[e.id]) for e in EVENTS]
OPEN = Journal(POLICY, "review", EVENTS[:1], boundaries=CUTS[:1])
END = Journal(POLICY, "review", EVENTS, boundaries=CUTS)
PAIR = Journal(
    POLICY, "review", EVENTS, boundaries=[CUTS[0], dict(kind="commit", events=["ci:1", "ci:2"])]
)
WORKER = """
import os,sys
from contextlib import contextmanager
from premisewire import parse, JournalStore
policy,_=parse(sys.argv[1])
store=JournalStore(sys.argv[2],policy,"review")
original=store._transaction
@contextmanager
def die_before_commit(*,write):
    with original(write=write) as db:
        db.execute("PRAGMA cache_size=1")
        yield db
        os._exit(41)
if sys.argv[3]=="before":
    store._transaction=die_before_commit
store.apply(sys.stdin.buffer.read(),target=sys.argv[4])
os._exit(42)
"""


class JournalStoreTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "desk #1%?.sqlite"
        self.store = self.reopen()
        self.store.apply(OPEN.update(), target=OPEN.pin)

    def reopen(self):
        return JournalStore(self.db, POLICY, "review")

    def sql(self, query):
        with closing(sqlite3.connect(self.db)) as db, db:
            return db.execute(query).fetchall()

    def test_replica_groups_preserve_unobserved_intervals_on_both_sides(self):
        path = self.root / "origin"
        publisher = Replica(path, POLICY)
        publisher.receive(pack(POLICY, EVENTS[:1]), writers=POLICY.sources)
        publisher.receive(pack(POLICY, EVENTS), writers=POLICY.sources)
        source = publisher.journal("review")
        self.assertEqual(source.pin, PAIR.pin)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DELETE FROM pw_commits WHERE first_arrival=2")
        missing = publisher.journal("review")
        self.assertNotEqual(missing.pin, source.pin)
        data = missing.update(OPEN.pin, cached=True)
        self.store.apply(data, target=missing.pin, cache=publisher.snapshot())
        saved = self.reopen().read()
        self.assertEqual(saved.update(), missing.update())
        self.assertEqual(
            saved.visibility("passed", since=OPEN.pin)["findings"]["conflict"], "unknown"
        )
        self.assertEqual(saved.snapshot, source.snapshot)
        with self.assertRaises(WireError):
            self.store.apply(source.update(OPEN.pin), target=source.pin)
        with self.assertRaises(WireError):
            JournalStore(path, POLICY, "review")

    def test_racing_histories_with_identical_snapshots_cannot_both_win(self):
        ready = Barrier(4)

        def run(source, cached):
            reviewer = self.reopen()
            ready.wait(timeout=15)
            try:
                return reviewer.apply(
                    source.update(OPEN.pin, cached=cached),
                    target=source.pin,
                    cache=EVENTS if cached else None,
                ).pin
            except WireError as exc:
                self.assertIn("saved pin", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(run, j, c) for j in (END, PAIR) for c in (True, False)]
            results = [job.result(timeout=20) for job in jobs]
        winner = self.reopen().read()
        self.assertEqual(results.count(winner.pin), 2)
        self.assertEqual(results.count(None), 2)
        self.assertEqual(
            self.sql("select count(*) from pw_publications"), [(len(winner.boundaries),)]
        )

    def test_worker_exit_before_commit_and_before_reply(self):
        data = END.update(OPEN.pin)
        for stage, code, pin in (("before", 41, OPEN.pin), ("after", 42, END.pin)):
            child = subprocess.run(
                [sys.executable, "-c", WORKER, SOURCE, os.fspath(self.db), stage, END.pin],
                input=data,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(child.returncode, code, child.stderr)
            recovered = self.reopen().read()
            self.assertEqual(recovered.pin, pin)
            if stage == "before":
                with self.assertRaises(WireError):
                    Watch.replay(recovered, ["passed"], since=OPEN.pin, target=END.pin)
            watch, report = Watch.replay(recovered, ["passed"], since=OPEN.pin, target=pin)
            self.assertEqual(report["events"], 0 if stage == "before" else 2)
            self.assertEqual(
                report["answers"]["passed"]["findings"]["returned"],
                "no" if stage == "before" else "yes",
            )
            self.assertEqual(watch.receipt("passed")["status"], "supported")
        self.assertEqual(self.reopen().apply(data, target=END.pin).pin, END.pin)
        self.assertEqual(self.sql("SELECT count(*) FROM pw_publications"), [(3,)])

    def test_writable_store_recovers_a_spilled_transaction_on_next_read(self):
        # Force uncommitted pages to disk. No intervening connection can
        # repair the hot rollback journal for this already-open reviewer.
        policy, events = parse(
            SOURCE + "".join(f'ci:{n} + passed "{"x" * 250}"\n' for n in range(3, 403))
        )
        source = Journal(
            policy,
            "review",
            events,
            boundaries=[dict(kind="commit", events=[e.id]) for e in events],
        )
        child = subprocess.run(
            [sys.executable, "-c", WORKER, SOURCE, os.fspath(self.db), "before", source.pin],
            input=source.update(OPEN.pin),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(child.returncode, 41, child.stderr)
        self.assertGreater(Path(str(self.db) + "-journal").stat().st_size, 512)
        self.assertEqual(self.store.read().pin, OPEN.pin)
        self.assertEqual(
            self.store.apply(source.update(OPEN.pin), target=source.pin).pin, source.pin
        )

    def test_sql_write_failure_and_ignored_header_both_roll_back(self):
        for trigger in (
            "BEFORE INSERT ON pw_publications WHEN NEW.ordinal=3",
            "BEFORE UPDATE ON pw_journal",
        ):
            self.sql(f"CREATE TRIGGER deny {trigger} BEGIN SELECT RAISE(IGNORE); END")
            with self.assertRaisesRegex(WireError, "incomplete"):
                self.store.apply(END.update(OPEN.pin), target=END.pin)
            self.assertEqual(self.reopen().read().pin, OPEN.pin)
            self.sql("DROP TRIGGER deny")
        self.sql(
            "CREATE TRIGGER abort_write BEFORE INSERT ON pw_publications WHEN NEW.ordinal=3 BEGIN SELECT RAISE(ABORT,'stop'); END"
        )
        with self.assertRaisesRegex(WireError, "database"):
            self.store.apply(END.update(OPEN.pin), target=END.pin)
        self.assertEqual(self.reopen().read().pin, OPEN.pin)

    def test_missing_or_changed_group_and_deleted_header_are_not_repaired(self):
        self.store.apply(END.update(OPEN.pin), target=END.pin)
        self.sql("UPDATE pw_publications SET payload=zeroblob(8) WHERE ordinal=2")
        with self.assertRaises(WireError):
            self.reopen().read()
        self.sql("DELETE FROM pw_publications WHERE ordinal=2")
        with self.assertRaises(WireError):
            self.store.apply(END.update(), target=END.pin)
        self.sql("DELETE FROM pw_journal")
        with self.assertRaises(WireError):
            self.reopen()
        self.assertEqual(self.sql("select count(*) from pw_journal"), [(0,)])

    def test_reject_shifted_row_boundary_even_if_full_bytes_match(self):
        self.store.apply(END.update(OPEN.pin), target=END.pin)
        with closing(sqlite3.connect(self.db)) as db, db:
            blobs = [
                x for (x,) in db.execute("SELECT payload FROM pw_publications ORDER BY ordinal")
            ]
            db.execute(
                "UPDATE pw_publications SET payload=? WHERE ordinal=1", (blobs[0] + blobs[1][:1],)
            )
            db.execute("UPDATE pw_publications SET payload=? WHERE ordinal=2", (blobs[1][1:],))
        with self.assertRaisesRegex(WireError, "boundaries"):
            self.store.read()

    def test_persistent_identity_and_read_only_mode(self):
        with self.assertRaises(WireError):
            JournalStore(self.db, POLICY, "other")
        other, _ = parse(SOURCE.replace("queue", "other"))
        with self.assertRaises(WireError):
            JournalStore(self.db, other, "review")
        missing = self.root / "missing"
        with self.assertRaises(WireError):
            JournalStore(missing, POLICY, "review", read_only=True).read()
        self.assertFalse(missing.exists())
        reader = JournalStore(self.db, POLICY, "review", read_only=True)
        self.assertEqual(reader.read().pin, OPEN.pin)
        with self.assertRaises(WireError):
            reader.apply(END.update(OPEN.pin), target=END.pin)
        self.assertEqual(reader.read().pin, OPEN.pin)
