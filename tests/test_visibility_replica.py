"""Receiver histories must agree with transaction visibility across retries and upgrades."""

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

from experiments.visibility.replicas import replay
from premisewire import Replica, WireError, digest, pack, packet, parse, verify_visibility

POLICY, EVENTS = parse("""wire 1 depot
source shelf ready
source van ready
shelf:1 + ready "In stock."
van:1 + !ready "Disputed."
van:2 - van:1 "Wrong part."
""")
WRITERS = list(POLICY.sources)
WORKER = """
import os, sys
from premisewire import Replica, parse
policy,_=parse("wire 1 depot\\nsource shelf ready\\nsource van ready")
target=Replica(sys.argv[1],policy)
if sys.argv[2]=="before":
    def interrupt(connection,events):
        Replica._save(connection,events)
        os._exit(51)
    target._save=interrupt
target.receive_ack(sys.stdin.buffer.read(),writers=list(policy.sources))
os._exit(52)
"""


def frame(n):
    return pack(POLICY, EVENTS[:n])


class ReceiverHistoryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "consumer.sqlite"
        self.replica = Replica(self.db, POLICY)

    def restart(self):
        return Replica(self.db, POLICY)

    def sql(self, statement):
        with closing(sqlite3.connect(self.db)) as db, db:
            return db.execute(statement).fetchall()

    def advance(self, n):
        return self.replica.receive(frame(n), writers=WRITERS)

    def test_writer_publishes_between_reading_events_and_commit_ranges(self):
        self.sql("PRAGMA journal_mode=WAL")
        self.advance(1)
        reader = self.restart()
        original = reader._load

        def load_then_publish(db):
            log = original(db)
            self.assertEqual(self.advance(3), 2)
            return log

        reader._load = load_then_publish
        _, after, groups = reader.observations()
        self.assertEqual(after[1], EVENTS[:1])
        self.assertEqual(groups, [dict(kind="commit", events=["shelf:1"])])
        self.assertEqual(len(self.restart().observations()[2]), 2)

    def test_distinct_receivers_can_share_a_final_digest(self):
        self.advance(1)
        pin = digest(POLICY, self.replica.snapshot())
        self.advance(2)
        self.advance(3)
        other = Replica(self.root / "other", POLICY)
        other.receive(frame(1), writers=WRITERS)
        other.receive(frame(3), writers=WRITERS)
        single = self.restart().visibility("ready", since=pin)
        paired = other.visibility("ready", since=pin)
        self.assertEqual(single["after_snapshot"], paired["after_snapshot"])
        self.assertEqual(single["findings"]["conflict"], "yes")
        self.assertEqual(paired["findings"]["conflict"], "no")
        before, after, boundaries = other.observations(since=pin)
        with self.assertRaises(WireError):
            verify_visibility(before, after, "ready", single, boundaries=boundaries)

    def test_opening_must_be_a_known_cut_and_tip_can_be_empty_window(self):
        self.advance(3)
        for invalid in [digest(POLICY, EVENTS[:2]), "bad", {}, False]:
            with self.assertRaises(WireError):
                self.restart().observations(since=invalid)
        report = self.replica.visibility("ready", since=digest(POLICY, EVENTS))
        self.assertEqual(report["steps"], [])
        self.assertEqual(report["before"], "supported")
        empty = digest(POLICY, ())
        self.assertEqual(self.replica.observations(since=empty), self.replica.observations())

    def test_duplicate_overlapping_and_refused_packets(self):
        self.assertEqual(self.advance(1), 1)
        self.assertEqual(self.advance(1), 0)
        before = self.replica.observations()
        with self.assertRaises(WireError):
            self.replica.receive(frame(3), writers=["shelf"])
        self.assertEqual(self.restart().observations(), before)
        self.assertEqual(self.replica.receive(packet(POLICY, EVENTS), writers=WRITERS), 2)
        self.assertEqual(self.advance(2), 0)
        self.assertEqual(self.advance(3), 0)
        self.assertEqual(
            self.sql("SELECT first_arrival,last_arrival FROM pw_commits ORDER BY 1"),
            [(1, 1), (2, 3)],
        )
        self.assertEqual(self.replica.observations()[2][1]["events"], ["van:1", "van:2"])

    def test_legacy_and_unrecorded_tail_preserved_as_gaps(self):
        self.advance(1)
        self.sql("DROP TABLE pw_commits")
        receiver = self.restart()
        self.assertEqual(receiver.observations()[2], [dict(kind="gap", events=["shelf:1"])])
        pin = digest(POLICY, EVENTS[:1])
        receiver.receive(frame(2), writers=WRITERS)
        self.advance(3)
        self.sql("DELETE FROM pw_commits WHERE first_arrival=3")
        receiver = self.restart()
        self.assertEqual([r["kind"] for r in receiver.observations()[2]], ["gap", "commit", "gap"])
        report = receiver.visibility("ready", since=pin)
        self.assertFalse(report["complete"])
        self.assertEqual(report["findings"]["returned"], "yes")
        self.assertEqual(report["findings"]["evidence_only"], "unknown")

    def test_deleted_interior_range_is_a_gap_not_a_single_commit(self):
        for n in (1, 2, 3):
            self.advance(n)
        self.sql("DELETE FROM pw_commits WHERE first_arrival<=2")
        before, after, boundaries = self.restart().observations()
        self.assertEqual(boundaries[0], dict(kind="gap", events=["shelf:1", "van:1"]))
        self.assertEqual(boundaries[1], dict(kind="commit", events=["van:2"]))
        with self.assertRaises(WireError):
            self.replica.observations(since=digest(POLICY, EVENTS[:1]))
        self.assertEqual(digest(*before), digest(POLICY, ()))
        self.assertEqual(digest(*after), digest(POLICY, EVENTS))

    def test_detect_corrupt_group_including_one_before_the_pin(self):
        self.advance(1)
        self.advance(3)
        self.sql("UPDATE pw_commits SET checksum=zeroblob(32) WHERE first_arrival=1")
        with self.assertRaisesRegex(WireError, "does not match"):
            self.restart().visibility("ready", since=digest(POLICY, EVENTS[:1]))

    def test_detect_invalid_journal_range_and_discontinuous_arrivals(self):
        self.advance(3)
        self.sql("UPDATE pw_commits SET last_arrival=4")
        with self.assertRaisesRegex(WireError, "commit range"):
            self.replica.observations()
        self.sql("UPDATE pw_events SET arrival=7 WHERE arrival=3")
        with self.assertRaisesRegex(WireError, "arrival history"):
            self.replica.observations()

    def test_failed_journal_insert_rolls_back_all_new_events(self):
        self.advance(1)
        self.sql("""CREATE TRIGGER fail_record BEFORE INSERT ON pw_commits
                     BEGIN SELECT RAISE(ABORT,'journal unavailable'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.advance(3)
        with self.assertRaises(sqlite3.IntegrityError):
            self.replica.record("van", "assert", "!ready", "Disputed.")
        self.assertEqual(self.restart().snapshot(), EVENTS[:1])
        self.assertEqual(len(self.replica.observations()[2]), 1)

    def test_parallel_retries_record_only_the_winning_merge(self):
        self.advance(1)
        ready = Barrier(4)

        def deliver():
            ready.wait(timeout=10)
            return self.advance(3)

        with ThreadPoolExecutor(max_workers=4) as workers:
            results = [workers.submit(deliver) for _ in range(4)]
            self.assertEqual(sorted(f.result(timeout=15) for f in results), [0, 0, 0, 2])
        self.assertEqual(len(self.restart().observations()[2]), 2)

    def test_record_and_stale_rejection(self):
        pin = digest(POLICY, ())
        self.replica.record("shelf", "assert", "ready", "In stock.", expected=pin)
        with self.assertRaises(WireError):
            self.replica.record("van", "assert", "!ready", "Disputed.", expected=pin)
        self.replica.record("van", "assert", "!ready", "Disputed.")
        self.replica.record("van", "retract", "van:1", "Wrong part.")
        r = self.restart().visibility("ready")
        self.assertEqual([s["status"] for s in r["steps"]], ["supported", "conflict", "supported"])

    def test_worker_dies_between_journal_and_commit_or_between_commit_and_ack(self):
        source = Replica(self.root / "sender.sqlite", POLICY)
        source.receive(frame(3), writers=WRITERS)
        data = source.prepare("desk")
        self.advance(1)
        for stage, code, length in (("before", 51, 1), ("after", 52, 3)):
            proc = subprocess.run(
                [sys.executable, "-c", WORKER, os.fspath(self.db), stage],
                input=data,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, code, proc.stderr)
            _, after, groups = self.restart().observations()
            self.assertEqual(len(after[1]), length)
            self.assertEqual([len(g["events"]) for g in groups], [1] if length == 1 else [1, 2])
            self.assertEqual(source.retry("desk"), data)
        ack = self.restart().receive_ack(data, writers=WRITERS)
        self.assertTrue(source.confirm("desk", ack))
        self.assertEqual(len(self.replica.observations()[2]), 2)

    def test_two_deliveries_one_ack_loss_per_group(self):
        result = replay([("item", POLICY, EVENTS, "ready", "supported")])
        self.assertEqual(result["differences"]["any"], 1)
        for peer, count in (("single", 3), ("paired", 2)):
            self.assertEqual(result["receivers"][peer]["retries"], count)
            self.assertEqual(result["receivers"][peer]["commits"], count)
