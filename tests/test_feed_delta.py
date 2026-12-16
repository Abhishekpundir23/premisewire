"""Transfer only the unseen observations without trusting the sender's claimed offset."""

import copy
import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import WireError, canonical
from premisewire.observer import (
    MAX_SAMPLES,
    NeedFullFeed,
    RunObserver,
    build_feed,
    feed_delta,
    restore_feed,
)
from premisewire.protocol import MAX_PACKET
from premisewire.tracked import TrackedTurnStore

if __package__:
    from .test_observer import build, sample
else:
    from test_observer import build, sample

A, B, C = sample(), sample(2, outcome="failure"), sample(3)
CASE = "parcel"


def head(feed):
    last = feed["samples"][-1]
    return dict(
        case=CASE,
        revision=len(feed["samples"]),
        fingerprint=last and last["fingerprint"],
        digest=feed["digest"],
    )


def digest(samples):
    pins = [s and s["fingerprint"] for s in samples]
    return hashlib.sha256(canonical(["premisewire/run-feed/1", CASE, pins]).encode()).hexdigest()


class DeltaPackets(unittest.TestCase):
    def setUp(self):
        self.start = build(A)
        self.target = build(A, B, None, C)
        self.ack = head(self.start)
        self.change = feed_delta(self.target, since=self.ack)

    def restore(self, change):
        return restore_feed(change, base=self.start, case_id=CASE, expected=self.target["digest"])

    def test_exact_suffix_has_no_prior_capture(self):
        self.assertEqual(
            self.change,
            dict(
                format="premisewire/run-delta/1",
                case=CASE,
                offset=1,
                base=digest([A]),
                digest=digest([A, B, None, C]),
                samples=[B, None, C],
            ),
        )
        self.assertNotIn(A["fingerprint"], canonical(self.change))
        self.assertEqual(self.restore(self.change), self.target)
        self.assertEqual(self.restore(canonical(self.change).encode() + b"\n"), self.target)

    def test_all_valid_offsets_and_cache_positions_including_outages(self):
        samples = [A, None, A, B, None, C]
        feeds = [build(*samples[:n]) for n in range(1, len(samples) + 1)]
        for end, target in enumerate(feeds):
            for index, base in enumerate(feeds[: end + 1]):
                change = feed_delta(canonical(target) + "\n", since=head(base))
                self.assertEqual(change["samples"], samples[index + 1 : end + 1])
                for cached in feeds[index:]:
                    restored = restore_feed(
                        change,
                        base=canonical(cached).encode(),
                        case_id=CASE,
                        expected=target["digest"],
                    )
                    self.assertEqual(target, restored)

    def test_wrong_or_ambiguous_acknowledgement(self):
        for ack in [
            None,
            {},
            [],
            self.ack | dict(outcome="advanced"),
            self.ack | dict(case="other"),
            self.ack | dict(digest="0" * 64),
            self.ack | dict(fingerprint=None),
            head(build(A, None, C)),
            *(self.ack | dict(revision=x) for x in [0, -1, True, 1.0, "1", 5]),
        ]:
            with self.subTest(ack=ack), self.assertRaises(WireError):
                feed_delta(self.target, since=ack)

    def test_caller_owns_unchanged_inputs(self):
        restored = self.restore(self.change)
        self.change["samples"][0]["receipt"].clear()
        restored["samples"][0]["receipt"].clear()
        self.assertEqual(self.start, build(A))
        self.assertEqual(self.target, build(A, B, None, C))

    def test_no_redundant_poll_after_current_capture_or_outage(self):
        for history in [[A], [A, None]]:
            base = build(*history)
            delta = feed_delta(base, since=head(base))
            self.assertEqual(delta["samples"], [])
            with self.assertRaises(WireError):
                restore_feed(
                    delta | dict(samples=[history[-1]]),
                    base=base,
                    case_id=CASE,
                    expected=base["digest"],
                )

    def test_recompute_even_if_altered_history_has_its_own_pin(self):
        prior = build(A, B, None)
        for row in [
            sample(1),
            sample(2, outcome="success"),
            sample(3, job_id=101),
            sample(3, repo="another/repo"),
            sample(3, workflow=73),
            sample(3, name="Other"),
        ]:
            change = feed_delta(build(A, B, None, C), since=head(prior))
            pin = digest([A, B, None, row])
            with self.subTest(row=row["fingerprint"]), self.assertRaises(WireError):
                restore_feed(
                    change | dict(samples=[row], digest=pin), base=prior, case_id=CASE, expected=pin
                )

    def test_cache_and_suffix_evidence_recomputed(self):
        for cache, index in [(False, 0), (True, 0)]:
            before = copy.deepcopy(self.start)
            change = copy.deepcopy(self.change)
            (before if cache else change)["samples"][index]["receipt"]["facts"].clear()
            with self.assertRaises(WireError):
                restore_feed(change, base=before, case_id=CASE, expected=self.target["digest"])
        damaged = copy.deepcopy(self.target)
        damaged["samples"][0]["status"] = "unknown"
        with self.assertRaises(WireError):
            feed_delta(damaged, since=self.ack)

    def test_pins_cannot_cross_cases_or_be_inferred(self):
        for case, pin in [
            ("other", self.target["digest"]),
            ("parcel", None),
            ("parcel", self.start["digest"]),
        ]:
            with self.assertRaises(WireError):
                restore_feed(self.change, base=self.start, case_id=case, expected=pin)
        other = build_feed(case_id="other", samples=[A])
        with self.assertRaisesRegex(WireError, "case"):
            restore_feed(self.change, base=other, case_id=CASE, expected=self.target["digest"])

    def test_rejects_noncanonical_wire_malformed_lengths_and_extra_fields(self):
        raw = canonical(self.change)
        for invalid in [
            raw + " ",
            raw + "\r\n",
            raw + "\n\n",
            b"\xff",
            '{"case":"parcel",' + raw[1:],
            " " * (MAX_PACKET + 1),
            [],
            True,
            None,
            b"",
            self.change | dict(extra=0),
            self.change | dict(format="premisewire/run-feed/1"),
            self.change | dict(samples=None),
            self.change | dict(samples=[None] * MAX_SAMPLES),
            self.change | dict(base="0" * 64),
            self.change | dict(samples=[B, C]),
            *(self.change | dict(offset=x) for x in [None, -1, 0, True, 1.0, MAX_SAMPLES]),
        ]:
            with self.assertRaises(WireError) as raised:
                self.restore(invalid)
            self.assertNotIsInstance(raised.exception, NeedFullFeed)

    def test_overlapping_cache_must_agree_even_with_same_final_capture(self):
        old = build(A, B, C)
        fork = build(A, None, C)
        with self.assertRaisesRegex(WireError, "conflicting"):
            restore_feed(
                feed_delta(old, since=self.ack), base=fork, case_id=CASE, expected=old["digest"]
            )
        with self.assertRaisesRegex(WireError, "base"):
            restore_feed(
                feed_delta(old, since=head(old)), base=fork, case_id=CASE, expected=old["digest"]
            )


class DurableDelta(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "live.db"
        self.turns = TrackedTurnStore.create(self.path)
        self.receiver = RunObserver(self.path)
        self.first, self.middle, self.last = build(A), build(A, B), build(A, B, C)
        self.change = feed_delta(self.last, since=head(self.middle))

    def full(self, packet):
        return self.receiver.apply(packet, case_id=CASE, expected=packet["digest"])

    def accept(self, packet, cache, delta=None):
        return RunObserver(self.path).apply_delta(
            self.change if delta is None else delta,
            base=cache,
            case_id=CASE,
            expected=packet["digest"],
        )

    def current(self):
        return self.receiver.head(case_id=CASE)

    def test_missing_database_history_is_not_authorized_by_a_full_cache(self):
        with self.assertRaises(NeedFullFeed):
            self.accept(self.last, self.last)
        with self.assertRaises(WireError):
            self.current()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM sqlite_master WHERE name='observer_streams'").fetchone()
            )
        self.full(self.first)
        with self.assertRaises(NeedFullFeed):
            self.accept(self.last, self.middle)
        self.assertEqual(self.current(), head(self.first))
        self.assertEqual(self.full(self.last)["outcome"], "advanced")
        self.assertEqual(self.accept(self.last, self.middle)["outcome"], "duplicate")

    def test_missing_or_short_cache_does_not_advance_the_store(self):
        self.full(self.middle)
        for cache in [None, self.first]:
            with self.assertRaises(NeedFullFeed):
                self.accept(self.last, cache)
            self.assertEqual(self.current(), head(self.middle))
        self.assertEqual(
            self.accept(self.last, self.middle), head(self.last) | dict(outcome="advanced")
        )
        self.assertEqual(self.full(self.middle), head(self.last) | dict(outcome="delayed"))

    def test_stale_ack_delayed_target_and_empty_replay_preserve_latest(self):
        self.full(self.first)
        original = self.current()
        before = feed_delta(self.middle, since=original)
        self.full(self.middle)
        current = feed_delta(self.last, since=original)
        self.assertEqual(self.accept(self.last, self.middle, current)["revision"], 3)
        self.assertEqual(
            self.accept(self.middle, self.last, before), head(self.last) | dict(outcome="delayed")
        )
        no_change = feed_delta(self.last, since=head(self.last))
        self.assertEqual(
            self.accept(self.last, self.last, no_change),
            head(self.last) | dict(outcome="duplicate"),
        )

    def test_same_tip_fork_and_wrong_cache_cannot_replace_current_history(self):
        fork = build(A, None, C)
        self.full(fork)
        for delta in [self.change, feed_delta(self.last, since=head(self.first))]:
            with self.assertRaisesRegex(WireError, "conflicting"):
                self.accept(self.last, self.middle, delta)
            self.assertEqual(self.current(), head(fork))

    def test_manual_case_is_never_a_delta_base(self):
        self.turns.publish(case_id=CASE, revision=2, fingerprint=B["fingerprint"])
        with self.assertRaisesRegex(WireError, "manual"):
            self.accept(self.last, self.middle)
        self.assertEqual(self.turns.head(case_id=CASE)["revision"], 2)
