"""Competing SQLite reviewers, changed prefixes and interrupted acknowledgements."""

import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from premisewire import Journal, JournalStore, WireError, parse

SOURCE = """wire 1 depot
source shelf ready
source van ready
shelf:1 + ready "In stock."
van:1 + !ready "Package damaged."
van:2 - van:1 "Different order."
shelf:2 - shelf:1 "Reservation expired."
"""
POLICY, EVENTS = parse(SOURCE)
CUTS = [dict(kind="commit", events=[e.id]) for e in EVENTS]
OPEN = Journal(POLICY, "desk", EVENTS[:1], boundaries=CUTS[:1])
SPLIT = Journal(POLICY, "desk", EVENTS[:3], boundaries=CUTS[:3])
LATER = Journal(POLICY, "desk", EVENTS, boundaries=CUTS)


def paired(kind):
    cuts = [CUTS[0], dict(kind=kind, events=["van:1", "van:2"])]
    return Journal(POLICY, "desk", EVENTS[:3], boundaries=cuts)


WORKER = """
import os, sys
from premisewire import JournalStore, parse

source, path, stage, base, target = sys.argv[1:]
policy, _ = parse(source)

class Worker(JournalStore):
    def _append(self, db, prior, new):
        db.execute("PRAGMA cache_size=1")
        db.execute("PRAGMA cache_spill=1")
        super()._append(db, prior, new)
        if stage == "before":
            os._exit(41)

with Worker(path, policy, "desk").session(target=base) as session:
    session.apply(sys.stdin.buffer.read(), target=target)
    os._exit(42)
"""


class SessionRecoveryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def reviewer(self, initial=OPEN, mode="delete"):
        desk = JournalStore(self.root / f"{mode}.sqlite", POLICY, "desk")
        with closing(sqlite3.connect(desk.path)) as db:
            self.assertEqual(db.execute(f"PRAGMA journal_mode={mode}").fetchone(), (mode,))
        desk.apply(initial.update(), target=initial.pin)
        return desk

    def refused(self, session, data, target, cache=None):
        before = session.journal.pin
        with self.assertRaises(WireError):
            session.apply(data, target=target, cache=cache)
        self.assertEqual(session.journal.pin, before)

    def test_four_live_reviewers_agree_on_one_branch_and_its_exact_retries(self):
        commit, gap = paired("commit"), paired("gap")
        self.assertEqual(commit.snapshot, gap.snapshot)
        self.assertNotEqual(commit.pin, gap.pin)

        def race(desk, gate, source, cached):
            with desk.session(target=OPEN.pin) as session:
                gate.wait(timeout=15)
                try:
                    saved = session.apply(
                        source.update(OPEN.pin, cached=cached),
                        target=source.pin,
                        cache=source.events if cached else None,
                    )
                except WireError:
                    self.assertEqual(session.journal.pin, OPEN.pin)
                    return None
                self.assertEqual(session.journal.pin, source.pin)
                self.assertEqual(saved.update(), source.update())
                return saved.pin

        for mode in ("delete", "wal"):
            with self.subTest(mode=mode), ThreadPoolExecutor(max_workers=4) as workers:
                desk = self.reviewer(mode=mode)
                gate = Barrier(4)
                jobs = [
                    workers.submit(race, desk, gate, source, cached)
                    for source in (commit, gap)
                    for cached in (False, True)
                ]
                results = [j.result(timeout=25) for j in jobs]
                winner = desk.read()
                self.assertCountEqual(results, [winner.pin, winner.pin, None, None])
                self.assertEqual(len(winner.boundaries), 2)
                conflict = winner.visibility("ready", since=OPEN.pin)["findings"]["conflict"]
                self.assertEqual(conflict, "no" if winner.pin == commit.pin else "unknown")

    def test_peer_commit_needs_the_right_packet_even_when_the_target_matches(self):
        desk = self.reviewer()
        data = SPLIT.update(OPEN.pin)
        with desk.session(target=OPEN.pin) as session:
            desk.apply(data, target=SPLIT.pin)
            self.assertEqual(session.journal.pin, OPEN.pin)
            self.refused(session, data[:-1], SPLIT.pin)
            self.refused(session, paired("commit").update(OPEN.pin), SPLIT.pin)
            cached = SPLIT.update(OPEN.pin, cached=True)
            self.refused(session, cached, SPLIT.pin, LATER.events)
            saved = session.apply(cached, target=SPLIT.pin, cache=SPLIT.events)
            self.assertEqual(saved.update(), SPLIT.update())
            self.assertEqual(session.journal.pin, SPLIT.pin)
            session.apply(LATER.update(SPLIT.pin), target=LATER.pin)
        self.assertEqual(desk.read().update(), LATER.update())

    def test_a_later_peer_tip_rejects_partial_delivery_and_wrong_opening(self):
        desk = self.reviewer()
        with desk.session(target=OPEN.pin) as session:
            desk.apply(LATER.update(OPEN.pin), target=LATER.pin)
            self.refused(session, SPLIT.update(OPEN.pin), SPLIT.pin)
            self.refused(session, LATER.update(SPLIT.pin), LATER.pin)
        with desk.session(target=LATER.pin) as fresh:
            self.assertEqual(fresh.journal.update(), LATER.update())

    def test_valid_rollback_cannot_be_repaired_by_a_stale_retry(self):
        desk = self.reviewer(SPLIT)
        with desk.session(target=SPLIT.pin) as session:
            with closing(sqlite3.connect(desk.path)) as other, other:
                other.execute("DELETE FROM pw_publications WHERE ordinal > 1")
                other.execute("UPDATE pw_journal SET tip=?, groups=1", (OPEN.pin,))
            self.assertEqual(desk.read().pin, OPEN.pin)
            self.refused(session, SPLIT.update(OPEN.pin), SPLIT.pin)
            self.refused(session, LATER.update(SPLIT.pin), LATER.pin)
        self.assertEqual(desk.read().pin, OPEN.pin)

    def test_same_header_after_evidence_edit_rejects_retry_and_extension(self):
        for mode in ("delete", "wal"):
            desk = self.reviewer(SPLIT, mode)
            with self.subTest(mode=mode), desk.session(target=SPLIT.pin) as session:
                with closing(sqlite3.connect(desk.path)) as other, other:
                    row = "SELECT payload FROM pw_publications WHERE ordinal=1"
                    (old,) = other.execute(row).fetchone()
                    edited = old.replace(b"In stock.", b"No stock.")
                    self.assertNotEqual(edited, old)
                    other.execute("UPDATE pw_publications SET payload=? WHERE ordinal=1", (edited,))
                self.refused(session, SPLIT.update(OPEN.pin), SPLIT.pin)
                self.refused(session, LATER.update(SPLIT.pin), LATER.pin)
                with closing(sqlite3.connect(desk.path)) as db:
                    self.assertEqual(db.execute(row).fetchone(), (edited,))
                    self.assertEqual(
                        db.execute("SELECT tip,groups FROM pw_journal").fetchone(), (SPLIT.pin, 3)
                    )

    def test_shifted_boundaries_with_identical_joined_payloads_block_ack(self):
        desk = self.reviewer()
        data = SPLIT.update(OPEN.pin)
        with desk.session(target=OPEN.pin) as session:
            desk.apply(data, target=SPLIT.pin)
            with closing(sqlite3.connect(desk.path)) as other, other:
                rows = other.execute("SELECT payload FROM pw_publications ORDER BY ordinal")
                (first,), (second,), _ = rows.fetchall()
                other.executemany(
                    "UPDATE pw_publications SET payload=? WHERE ordinal=?",
                    ((first + second[:1], 1), (second[1:], 2)),
                )
            self.refused(session, data, SPLIT.pin)
            with self.assertRaisesRegex(WireError, "boundaries"):
                desk.read()

    def test_peer_edit_just_before_acquiring_writer_lock_cannot_escape_replay(self):
        desk = self.reviewer(mode="wal")
        edits = []

        def trace(sql):
            # SQLite calls this just before executing the transaction opener.
            # Reading the version outside the lock would miss this commit.
            if sql.startswith("BEGIN") and not edits:
                with other:
                    other.execute("UPDATE pw_publications SET payload=x'00' WHERE ordinal=1")
                edits.append(other.total_changes)

        with closing(sqlite3.connect(desk.path)) as other:
            with desk.session(target=OPEN.pin) as session:
                session._db.set_trace_callback(trace)
                self.refused(session, SPLIT.update(OPEN.pin), SPLIT.pin)
                self.assertEqual(edits, [1])

    def test_spilled_worker_exit_then_lost_ack_with_live_session_and_restart(self):
        policy, events = parse(
            SOURCE + "".join(f'van:{n} + ready "{"x" * 250}"\n' for n in range(3, 403))
        )
        end = Journal(
            policy,
            "desk",
            events,
            boundaries=[dict(kind="commit", events=[e.id]) for e in events],
        )
        data = end.update(OPEN.pin)
        for mode, suffix in (("delete", "-journal"), ("wal", "-wal")):
            desk = self.reviewer(mode=mode)
            with self.subTest(mode=mode), desk.session(target=OPEN.pin) as session:
                for when, status in (("before", 41), ("after", 42)):
                    child = subprocess.run(
                        [sys.executable, "-c", WORKER, SOURCE, desk.path, when, OPEN.pin, end.pin],
                        input=data,
                        capture_output=True,
                        timeout=20,
                    )
                    self.assertEqual(child.returncode, status, child.stderr)
                    if when == "before":
                        self.assertGreater(Path(str(desk.path) + suffix).stat().st_size, 512)
                        # This live connection is first to touch the crashed store.
                        retry = session.apply(OPEN.update(), target=OPEN.pin)
                        self.assertEqual(retry.pin, OPEN.pin)
                        self.assertEqual(desk.read().pin, OPEN.pin)
                    else:
                        # Establish that the worker committed before retransmission.
                        self.assertEqual(desk.read().pin, end.pin)
                        self.assertEqual(session.journal.pin, OPEN.pin)
                        saved = session.apply(data, target=end.pin)
                        self.assertEqual(saved.pin, end.pin)
            reopened = JournalStore(desk.path, POLICY, "desk")
            with reopened.session(target=end.pin) as fresh:
                self.assertEqual(fresh.journal.update(), end.update())
                self.assertEqual(fresh.apply(data, target=end.pin).pin, end.pin)
