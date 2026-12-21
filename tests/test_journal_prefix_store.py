"""Partial deliveries must have the same durability and retry rules as full updates."""

import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import Journal, JournalStore, WireError, parse

POLICY, EVENTS = parse("""wire 1 claims
source desk packed held
rule allow dispatch <- packed
rule defer !dispatch <- held
desk:1 + packed "Box sealed"
desk:2 + held "Check address"
desk:3 - desk:2 "Address confirmed"
""")


def journal(events, receiver="office"):
    cuts = [dict(kind="commit", events=[e.id]) for e in events]
    return Journal(POLICY, receiver, events, boundaries=cuts)


OPENING = journal(EVENTS[:1])
LOCAL = journal(EVENTS[:2], "desk")
END = journal(EVENTS)
OTHER = journal((*EVENTS[:2], replace(EVENTS[2], value="desk:1", evidence="Box reopened")))
REQUEST = OPENING.inventory(LOCAL)
FRAME, SUFFIX = END.supply(OPENING, REQUEST)
OTHER_FRAME, OTHER_SUFFIX = OTHER.supply(OPENING, REQUEST)


def deliver(writer, *, local=LOCAL, suffix=SUFFIX, target=END.pin):
    return writer.apply_partial(FRAME, local=local, suffix=suffix, target=target)


class PartialJournalStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "office.db"
        self.store = JournalStore(self.path, POLICY, "office")
        self.store.apply(OPENING.update(), target=OPENING.pin)

    def sql(self, statement):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(statement)

    def test_reopen_after_lost_reply_and_retry_without_writes(self):
        self.assertEqual(deliver(self.store).update(), END.update())
        reopened = JournalStore(self.path, POLICY, "office")
        self.assertEqual(reopened.read().update(), END.update())
        with closing(sqlite3.connect(self.path)) as observer:
            before = observer.execute("PRAGMA data_version").fetchone()
            self.assertEqual(deliver(reopened).update(), END.update())
            with reopened.session(target=END.pin) as session:
                saved = session.journal
                self.assertIs(deliver(session), saved)
                self.assertEqual(session._db.total_changes, 0)
            self.assertEqual(observer.execute("PRAGMA data_version").fetchone(), before)

    def test_competing_withdrawal_and_changed_local_rejected_even_on_retry(self):
        self.assertEqual(OTHER_FRAME, FRAME)
        self.assertNotEqual(OTHER_SUFFIX, SUFFIX)
        changed = journal((EVENTS[0], replace(EVENTS[1], evidence="Check label")), "desk")
        with self.store.session(target=OPENING.pin) as session:
            for state in (OPENING, END):
                for writer in (self.store, session):
                    for options in (
                        dict(target=OTHER.pin),
                        dict(suffix=OTHER_SUFFIX),
                        dict(local=journal(EVENTS[:1], "desk")),
                        dict(local=changed),
                        dict(local=journal(EVENTS, "desk")),
                    ):
                        with self.subTest(state=state.pin, writer=type(writer), options=options):
                            with self.assertRaises(WireError):
                                deliver(writer, **options)
                            self.assertEqual(session.journal.pin, state.pin)
                            self.assertEqual(self.store.read().update(), state.update())
                self.assertEqual(deliver(session).pin, END.pin)

    def test_session_acknowledges_only_the_checked_peer_delivery(self):
        with self.store.session(target=OPENING.pin) as session:
            deliver(self.store, suffix=OTHER_SUFFIX, target=OTHER.pin)
            with self.assertRaisesRegex(WireError, "changed"):
                deliver(session)
            self.assertEqual(session.journal.pin, OPENING.pin)
            self.assertEqual(self.store.read().pin, OTHER.pin)
            saved = deliver(session, suffix=OTHER_SUFFIX, target=OTHER.pin)
            self.assertEqual(saved.update(), OTHER.update())
            self.assertEqual(session._db.total_changes, 0)

    def test_retry_rechecks_peer_edit_even_if_header_matches(self):
        with self.store.session(target=OPENING.pin) as session:
            saved = deliver(session)
            self.sql("DELETE FROM pw_publications WHERE ordinal=2")
            with self.assertRaisesRegex(WireError, "missing"):
                deliver(session)
            self.assertIs(session.journal, saved)

    def test_failure_on_second_group_leaves_neither_group_saved(self):
        self.sql(
            "CREATE TRIGGER stop BEFORE INSERT ON pw_publications WHEN NEW.ordinal=3 "
            "BEGIN SELECT RAISE(ABORT,'second group'); END"
        )
        with self.store.session(target=OPENING.pin) as session:
            for writer in (self.store, session):
                with self.assertRaisesRegex(WireError, "second group"):
                    deliver(writer)
                self.assertEqual(session.journal.pin, OPENING.pin)
                self.assertEqual(self.store.read().update(), OPENING.update())
            self.sql("DROP TRIGGER stop")
            self.assertEqual(deliver(session).pin, END.pin)
        self.assertEqual(self.store.read().update(), END.update())

    def test_empty_suffix_then_full_delivery_share_retained_history(self):
        middle = journal(EVENTS[:2])
        frame, suffix = middle.supply(OPENING, REQUEST)
        self.assertEqual(suffix, b"")
        with (
            patch.object(self.store, "_read", wraps=self.store._read) as scan,
            self.store.session(target=OPENING.pin) as session,
        ):
            result = session.apply_partial(frame, local=LOCAL, suffix=suffix, target=middle.pin)
            self.assertEqual(result.pin, middle.pin)
            session.apply(END.update(middle.pin), target=END.pin)
            self.assertEqual(scan.call_count, 1)
        self.assertEqual(self.store.read().update(), END.update())

    def test_read_only_and_closed_session_cannot_write(self):
        reader = JournalStore(self.path, POLICY, "office", read_only=True)
        with self.assertRaisesRegex(WireError, "read-only"):
            deliver(reader)
        with self.store.session(target=OPENING.pin) as session:
            self.assertEqual(session.journal.pin, OPENING.pin)
        with self.assertRaisesRegex(WireError, "closed"):
            deliver(session)
        self.assertEqual(reader.read().update(), OPENING.update())
