"""Recover approved answers while SQLite publishers and display permissions change."""

import multiprocessing
import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import premisewire as pw
from examples.correction_answer_demo import POLICY, approve, encode


def _interrupt(path, commit):
    writer = pw.Replica(path, POLICY)
    with writer._transaction(write=True) as db:
        event = writer._load(db).issue("audit", "assert", "!east.pass", "Missing tile.")
        writer._save(db, [event])
        if not commit:
            os._exit(71)
    os._exit(72)


class ReplicaObserverRaces(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.source = pw.Replica(root / "source.db", POLICY)
        with closing(sqlite3.connect(self.source.path)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        self.source.record("qa", "assert", "!east.pass", "QA saw the preview.")
        before = self.source.journal("desk")
        queue = pw.CorrectionQueue.create(root / "review.db")
        data, edit = approve(self.source, queue, before)
        self.after = self.source.journal("desk")
        self.store = pw.JournalStore(root / "reader.db", POLICY, "desk")
        self.store.apply(self.after.update(), target=self.after.pin)
        self.access = dict(
            data=data,
            before=before,
            after=self.after,
            edit=edit,
            review_id=pw.correction_queue_id(queue),
            generation=1,
        )
        self.display = 7

    def refresh(self, observer, fetch=None):
        def latest():
            if self.display is None:
                return None
            return dict(
                scope="correction-answer",
                receiver="desk",
                goal="east.pass",
                after=self.after.pin,
                pin=observer.pin(),
                generation=self.display,
            )

        return pw.refresh_correction_answer(
            **self.access, store=self.store, latest=latest, fetch=fetch or observer.fetch
        )

    def test_writer_exit_before_and_after_commit_then_reader_restart(self):
        with pw.observe_replica(self.source, "desk", opening=self.after.pin) as obs:
            for commit in (False, True):
                proc = multiprocessing.get_context("spawn").Process(
                    target=_interrupt, args=(self.source.path, commit)
                )
                proc.start()
                try:
                    proc.join(20)
                    self.assertEqual(proc.exitcode, 72 if commit else 71)
                finally:
                    if proc.is_alive():
                        proc.kill()
                        proc.join(10)
                    proc.close()
                observed = obs.pin()
                current = self.source.journal("desk")
                self.assertEqual(observed, current.pin)
                self.assertEqual(current.pin == self.after.pin, not commit)
            answer = self.refresh(obs)
            self.assertEqual(answer["status"], "conflict")
            frame = obs.fetch(self.after.pin, current.pin)
        self.store = pw.JournalStore(self.store.path, POLICY, "desk")
        self.assertEqual(self.store.apply(frame, target=current.pin).boundaries, current.boundaries)
        reopened = pw.Replica(self.source.path, POLICY)
        with pw.observe_replica(reopened, "desk", opening=current.pin) as obs:
            fetch = Mock(side_effect=AssertionError("unnecessary delivery"))
            self.assertEqual(encode(self.refresh(obs, fetch)), encode(answer))
            fetch.assert_not_called()

    def test_publication_during_wal_reload_refuses_then_resamples(self):
        writer = pw.Replica(self.source.path, POLICY)
        load = self.source._load

        def overlap(db):
            snapshot = load(db)
            writer.record("audit", "retract", "audit:1", "Withdrawn before display.")
            return snapshot

        with pw.observe_replica(self.source, "desk", opening=self.after.pin) as obs:
            writer.record("audit", "assert", "!east.pass", "Incomplete.")
            with patch.object(self.source, "_load", side_effect=overlap):
                with self.assertRaisesRegex(pw.WireError, r"^Replica observation unavailable\.$"):
                    obs.pin()
            target = writer.journal("desk")
            self.assertEqual(len(target.events), len(self.after.events) + 2)
            self.assertEqual(obs.pin(), target.pin)
            self.assertEqual(obs.fetch(self.after.pin, target.pin), target.update(self.after.pin))
            self.assertEqual(self.refresh(obs)["status"], "supported")

    def test_publication_while_encoding_cached_suffix_withholds_the_old_frame(self):
        writer = pw.Replica(self.source.path, POLICY)
        update = pw.Journal.update

        def overlap(journal, saved):
            frame = update(journal, saved)
            writer.record("audit", "retract", "audit:1", "Inspection withdrawn.")
            return frame

        with pw.observe_replica(self.source, "desk", opening=self.after.pin) as obs:
            writer.record("audit", "assert", "!east.pass", "Incomplete.")
            previous = obs.pin()
            with patch.object(pw.Journal, "update", overlap):
                with self.assertRaisesRegex(pw.WireError, r"^Replica observation unavailable\.$"):
                    obs.fetch(self.after.pin, previous)
            target = writer.journal("desk")
            self.assertNotEqual(previous, target.pin)
            self.assertEqual(obs.fetch(self.after.pin, target.pin), target.update(self.after.pin))

    def test_revocation_and_renewal_during_fetch_do_not_publish_the_recovered_answer(self):
        with pw.observe_replica(self.source, "desk", opening=self.after.pin) as obs:
            self.source.record("audit", "assert", "!east.pass", "Incomplete.")

            for generation, expected in ((7, None), (8, 9)):
                self.display = generation

                def change_access(saved, target, new_grant=expected):
                    frame = obs.fetch(saved, target)
                    self.display = new_grant
                    return frame

                with self.assertRaisesRegex(
                    pw.WireError, r"^Current correction answer unavailable\.$"
                ):
                    self.refresh(obs, change_access)
                self.assertEqual(self.display, expected)
                self.assertEqual(self.store.read().pin, self.after.pin)
            answer = self.refresh(obs)
            self.assertEqual((answer["status"], answer["generation"]), ("conflict", 9))

    def test_late_replacement_changes_pin_even_when_counts_and_verdict_match(self):
        with pw.observe_replica(self.source, "desk", opening=self.after.pin) as obs:
            self.source.record("audit", "assert", "east.pass", "Independent check.")
            prior = self.refresh(obs)
            self.source.record("audit", "retract", "audit:1", "Old check withdrawn.")

            def publish_during_delivery(saved, target):
                frame = obs.fetch(saved, target)
                self.source.record("audit", "assert", "east.pass", "Second check.")
                return frame

            self.assertRaises(pw.WireError, self.refresh, obs, publish_during_delivery)
            self.assertEqual(self.store.read().pin, prior["pin"])
            latest = self.refresh(obs)
            self.assertNotEqual(latest["pin"], prior["pin"])
            self.assertEqual((prior["status"], latest["status"]), ("supported", "supported"))
            self.assertEqual((prior["support"], latest["support"]), (2, 2))
            self.assertEqual(self.store.read().pin, self.source.journal("desk").pin)
