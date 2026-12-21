"""A checked journal supplies events, never the receiving desk's publication order."""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import Journal, JournalStore, Watch, WireError, parse, protocol

SOURCE = """wire 1 booking
source room vacant
source desk repair
source tech tested
rule can_book book <- vacant & tested
rule stop !book <- repair
room:1 + vacant "Room 6"
tech:1 + tested "✓"
desk:1 + repair "Window"
desk:2 - desk:1 "Room 9"
room:2 - room:1 "New booking"
tech:2 - tech:1 "Expired"
"""
POLICY, EVENTS = parse(SOURCE)
CUTS = [dict(kind="commit", events=[event.id]) for event in EVENTS]


def desk(n):
    return Journal(POLICY, "booking", EVENTS[:n], boundaries=CUTS[:n])


def source(events, policy=POLICY):
    return Journal(
        policy,
        "archive",
        events,
        boundaries=[dict(kind="gap", events=[e.id for e in events])] if events else [],
    )


class JournalCacheTest(unittest.TestCase):
    def test_only_new_events_enter_the_receiving_log(self):
        before, after = desk(2), desk(5)
        checked = source(EVENTS[:5])
        self.assertNotEqual(before.events, checked.events[:2])
        frame = after.update(before.pin, cached=True)
        original = protocol._Log.append
        touched = []

        def record(log, event):
            touched.append(event.id)
            original(log, event)

        with patch.object(protocol._Log, "append", record):
            got = before.apply(frame, target=after.pin, cache=checked)
            self.assertEqual(touched, [e.id for e in EVENTS[2:5]])
            touched.clear()
            self.assertIs(got.apply(frame, target=after.pin, cache=checked), got)
            self.assertEqual(touched, [])
            self.assertIs(got.apply(frame, target=after.pin, cache=list(checked.events)), got)
            self.assertEqual(touched, [e.id for e in checked.events])
        self.assertEqual(got.update(), after.update())

    def test_order_can_cross_writers_and_the_source_need_not_have_our_opening(self):
        opening, closing = desk(2), desk(4)
        # The archive sees the repair first. Its writer histories are identical.
        reverse = EVENTS[2:4] + EVENTS[:2]
        cache = Journal(POLICY, "office", reverse, boundaries=CUTS[2:4] + CUTS[:2])
        self.assertEqual(cache.snapshot, closing.snapshot)
        self.assertNotIn(opening.pin, cache.pins)
        original = cache.update()
        view = Watch(opening, ["book", "repair"])
        for kind, held in (("commit", "no"), ("gap", "unknown"), ("separate", "yes")):
            cuts = (
                CUTS[:4]
                if kind == "separate"
                else [*CUTS[:2], dict(kind=kind, events=["desk:1", "desk:2"])]
            )
            end = Journal(POLICY, "booking", EVENTS[:4], boundaries=cuts)
            delta = end.update(opening.pin, cached=True)
            got, report = view.advance(delta, target=end.pin, cache=cache)
            self.assertEqual(got.journal.update(), end.update())
            self.assertEqual(report["answers"]["book"]["findings"]["conflict"], held)
            self.assertEqual(report, view.advance(end.update(opening.pin), target=end.pin)[1])
            with self.assertRaises(WireError):
                view.advance(delta, target=cache.pin, cache=cache)
            self.assertEqual(cache.update(), original)

    def test_cache_is_exact_even_on_retry_or_withdrawn_assertions(self):
        opening, closing = desk(2), desk(5)
        frame = closing.update(opening.pin, cached=True)
        wrong_policy, _ = parse(SOURCE.replace("booking", "seating"))
        _, old = parse(SOURCE.replace("Room 6", "Room 8"))
        _, late = parse(SOURCE.replace("Window", "Door"))
        for cache in (
            source(old[:5]),
            source(late[:5]),
            source(EVENTS[:4]),
            source(EVENTS),
            source(EVENTS[1:4]),
            Journal(wrong_policy, "archive"),
            closing.snapshot,
            dict(events=closing.events),
            False,
            None,
        ):
            for reader in (opening, closing):
                with self.subTest(reader=reader.pin), self.assertRaises(WireError):
                    reader.apply(frame, target=closing.pin, cache=cache)
        self.assertEqual(opening.pin, desk(2).pin)
        self.assertEqual(closing.pin, desk(5).pin)

    def test_empty_history_still_checks_canonical_policy_identity(self):
        start = desk(0)
        empty = start.update(cached=True)
        renamed, _ = parse(SOURCE.replace("booking", "cinema"))
        with self.assertRaisesRegex(WireError, "policy"):
            start.apply(empty, target=start.pin, cache=Journal(renamed, "archive"))
        with self.assertRaises(WireError):
            start.apply(empty, target=start.pin, cache=source(EVENTS))
        with self.assertRaises(WireError):
            start.apply(start.update(), target=start.pin, cache=source(()))
        equivalent, _ = parse(SOURCE.replace("vacant & tested", "tested & vacant"))
        cache = Journal(equivalent, "archive")
        self.assertIs(start.apply(empty, target=start.pin, cache=cache), start)
        end = desk(2)
        checked = source(EVENTS[:2], equivalent)
        self.assertEqual(
            start.apply(end.update(cached=True), target=end.pin, cache=checked).pin, end.pin
        )

    def test_cache_remains_a_snapshot_after_extension_and_mutating_original_inputs(self):
        policy = deepcopy(POLICY)
        rows = list(EVENTS[:4])
        saved = source(rows, policy)
        policy.sources.clear()
        rows.clear()
        saved.boundaries[0]["events"].clear()
        extended = Journal(POLICY, "archive", EVENTS, boundaries=saved.boundaries + CUTS[4:])
        ahead = saved.apply(extended.update(saved.pin), target=extended.pin)
        start, end = desk(2), desk(4)
        update = end.update(start.pin, cached=True)
        with self.assertRaises(WireError):
            start.apply(update, target=end.pin, cache=ahead)
        self.assertEqual(start.apply(update, target=end.pin, cache=saved).pin, end.pin)
        self.assertEqual(len(saved.events), 4)

    def test_groupings_remain_bound_to_target_and_retries_to_prior_bytes(self):
        start, end = desk(2), desk(4)
        together = Journal(
            POLICY,
            "booking",
            EVENTS[:4],
            boundaries=CUTS[:2] + [dict(kind="commit", events=["desk:1", "desk:2"])],
        )
        frame = end.update(start.pin, cached=True)
        grouped = together.update(start.pin, cached=True)
        cache = source(EVENTS[:4])
        for reader in (start, end):
            for bad in (grouped, frame[:-1], frame + b"\x80", frame[:36] + b"\xff"):
                with self.assertRaises(WireError):
                    reader.apply(bad, target=end.pin, cache=cache)
        with self.assertRaises(WireError):
            start.apply(frame, target=together.pin, cache=cache)
        with self.assertRaises(WireError):
            desk(0).apply(frame, target=end.pin, cache=cache)

    def test_durable_restart_switches_cache_sources_without_adopting_their_receiver(self):
        a, b, c = desk(2), desk(4), desk(6)
        with TemporaryDirectory() as folder:
            target = Path(folder) / "desk.db"
            store = JournalStore(target, POLICY, "booking")
            store.apply(a.update(cached=True), target=a.pin, cache=source(EVENTS[:2]))
            data = b.update(a.pin, cached=True)
            with store.session(target=a.pin) as reviewer:
                with self.assertRaises(WireError):
                    reviewer.apply(data, target=b.pin, cache=source(EVENTS))
                self.assertEqual(store.read().pin, a.pin)
                saved = reviewer.apply(data, target=b.pin, cache=source(EVENTS[:4]))
                self.assertIs(reviewer.apply(data, target=b.pin, cache=b), saved)
            with JournalStore(target, POLICY, "booking").session(target=b.pin) as reviewer:
                received = reviewer.apply(
                    c.update(b.pin, cached=True), target=c.pin, cache=source(EVENTS)
                )
                self.assertEqual(received.update(), c.update())
            self.assertEqual(store.read().update(), c.update())
