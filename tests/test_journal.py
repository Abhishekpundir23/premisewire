"""Journal pin, compact wire and immutable prefix behavior."""

import copy
import unittest
from unittest.mock import patch

from premisewire import Journal, WireError, digest, make_event, parse, protocol, trace_visibility

POLICY, EVENTS = parse("""wire 1 depot
source van stock
source shelf stock
shelf:1 + stock "Café open."
van:1 + !stock "In transit."
van:2 - van:1 "🚐 returned."
""")
SINGLE = [dict(kind="commit", events=[e.id]) for e in EVENTS]
BATCH = [SINGLE[0], dict(kind="commit", events=["van:1", "van:2"])]


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.empty = Journal(POLICY, "desk")
        self.start = Journal(POLICY, "desk", EVENTS[:1], boundaries=SINGLE[:1])
        self.pair = Journal(POLICY, "desk", EVENTS, boundaries=BATCH)
        self.single = Journal(POLICY, "desk", EVENTS, boundaries=SINGLE)

    def test_root_group_and_receiver_bind_the_same_snapshot_differently(self):
        other = Journal(POLICY, "shop", EVENTS, boundaries=SINGLE)
        self.assertEqual(other.snapshot, self.single.snapshot)
        self.assertEqual(self.single.snapshot, self.pair.snapshot)
        self.assertEqual(len({j.pin for j in (other, self.single, self.pair)}), 3)
        self.assertEqual(self.pair.pins, (self.empty.pin, self.start.pin, self.pair.pin))
        self.assertNotEqual(other.pins[0], self.empty.pin)
        changed, _ = parse("wire 1 elsewhere\nsource shelf stock\nsource van stock")
        self.assertNotEqual(Journal(changed, "desk").pin, self.empty.pin)
        self.assertEqual(self.single.visibility("stock")["findings"]["conflict"], "yes")
        self.assertEqual(self.pair.visibility("stock")["findings"]["conflict"], "no")
        for bad in (
            self.single.pin,
            other.pin,
            self.start.snapshot,
            digest(POLICY, EVENTS[:2]),
            {},
            False,
            "",
        ):
            with self.assertRaises(WireError):
                self.pair.update(bad)
            with self.assertRaises(WireError):
                self.pair.visibility("stock", since=bad)

    def test_fixed_bytes_lengths_and_unicode(self):
        head = bytes.fromhex(self.start.pin)
        active = b"\x01\x00\x80\x00\x0bIn transit."
        text = EVENTS[-1].evidence.encode()
        withdrawn = b"\x81\x80\x01\x00" + bytes([len(text)]) + text
        self.assertEqual(self.pair.update(self.start.pin), b"PWJ1" + head + active + withdrawn)
        self.assertEqual(
            self.pair.update(self.start.pin, cached=True), b"PWC1" + head + b"\x01\x81"
        )
        self.assertEqual(
            self.single.update(self.start.pin, cached=True), b"PWC1" + head + b"\x81\x81"
        )
        self.assertEqual(self.pair.update(self.pair.pin), b"PWJ1" + bytes.fromhex(self.pair.pin))
        self.assertNotIn(EVENTS[0].evidence.encode(), self.pair.update(self.start.pin))
        self.assertEqual(self.empty.apply(self.pair.update(), target=self.pair.pin).events, EVENTS)

    def test_cache_and_full_modes_produce_identical_replay(self):
        expected = trace_visibility(
            (POLICY, EVENTS[:1]), (POLICY, EVENTS), "stock", boundaries=BATCH[1:]
        )
        for cached in (False, True):
            options = dict(target=self.pair.pin, cache=EVENTS if cached else None)
            data = self.pair.update(self.start.pin, cached=cached)
            result = self.start.apply(data, **options)
            self.assertEqual(result.events, EVENTS)
            self.assertEqual(result.visibility("stock", since=self.start.pin), expected)
            self.assertIs(result.apply(data, **options), result)
            self.assertIs(result.apply(result.update(result.pin, cached=cached), **options), result)
            self.assertEqual(result.visibility("stock", since=result.pin)["steps"], [])
            self.assertEqual(self.start.events, EVENTS[:1])

    def test_gap_is_a_distinct_kind_and_cannot_hide_a_known_save(self):
        gap = Journal(POLICY, "desk", EVENTS, boundaries=[SINGLE[0], dict(BATCH[1], kind="gap")])
        self.assertEqual(gap.update(cached=True)[-1], 0xC1)
        for mode in (False, True):
            data = gap.update(self.start.pin, cached=mode)
            kwargs = dict(cache=EVENTS if mode else None)
            got = self.start.apply(data, target=gap.pin, **kwargs)
            self.assertEqual(got.visibility("stock")["findings"]["conflict"], "unknown")
            self.assertEqual(got.boundaries, gap.boundaries)
            with self.assertRaises(WireError):
                self.start.apply(data, target=self.pair.pin, **kwargs)
            with self.assertRaises(WireError):
                got.apply(self.pair.update(cached=mode), target=gap.pin, **kwargs)

    def test_new_suffix_does_not_rehash_saved_events(self):
        actual = []
        original = protocol._hash

        def record(value):
            if isinstance(value, dict) and "evidence" in value:
                actual.append(value["evidence"])
            return original(value)

        with patch.object(protocol, "_hash", record):
            result = self.start.apply(self.single.update(self.start.pin), target=self.single.pin)
        self.assertEqual(actual, [e.evidence for e in EVENTS[1:]])
        self.assertEqual(result.pin, self.single.pin)
        self.assertEqual(self.start.events, EVENTS[:1])

    def test_noncanonical_interleaving_only_allowed_at_source(self):
        groups = [dict(kind="commit", events=["van:1", "shelf:1"]), SINGLE[-1]]
        source = Journal(POLICY, "desk", (EVENTS[1], EVENTS[0], EVENTS[2]), boundaries=groups)
        self.assertEqual(source.events, EVENTS)
        self.assertEqual(source.boundaries[0]["events"], ["shelf:1", "van:1"])
        raw = source.update(cached=True)
        self.assertEqual(raw[36:], bytes([0, 129, 129]))
        for tail in ([1, 128, 129], [32, 129, 129], [64, 129, 129], [0, 130, 129], [0, 129, 1]):
            with self.assertRaises(WireError):
                self.empty.apply(raw[:36] + bytes(tail), target=source.pin, cache=EVENTS)
        first, second = EVENTS[:2]
        n = 36 + 5 + len(first.evidence.encode())
        end = n + 5 + len(second.evidence.encode())
        raw = source.update()
        bad = raw[:36] + b"\x01" + raw[n + 1 : end] + b"\x80" + raw[37:n] + raw[end:]
        with self.assertRaises(WireError):
            self.empty.apply(bad, target=source.pin)

    def test_every_truncation_and_one_byte_change_is_rejected_even_on_retry(self):
        for cached in (False, True):
            raw = self.pair.update(self.start.pin, cached=cached)
            options = dict(target=self.pair.pin, cache=EVENTS if cached else None)
            for i in range(len(raw)):
                for value in [raw[:i], raw[:i] + bytes([raw[i] ^ 1]) + raw[i + 1 :]]:
                    for receiver in (self.start, self.pair):
                        with self.assertRaises(WireError):
                            receiver.apply(value, **options)
        self.assertEqual(self.start.events, EVENTS[:1])

    def test_reject_cache_disagreement_extra_missing_and_wrong_mode(self):
        cached = self.single.update(self.start.pin, cached=True)
        raw = self.single.update(self.start.pin)
        other = make_event(POLICY, EVENTS, "van", "assert", "stock", "Another update")
        changed = make_event(POLICY, EVENTS[:2], "van", "retract", "van:1", "Different")
        fork = make_event(POLICY, (), "shelf", "assert", "stock", "Different")
        for cache in (
            None,
            False,
            [],
            EVENTS[1:],
            EVENTS[:-1],
            EVENTS + (other,),
            EVENTS[:2] + (changed,),
            (fork,) + EVENTS[1:],
            EVENTS * 700,
        ):
            with self.assertRaises(WireError):
                self.start.apply(cached, target=self.single.pin, cache=cache)
        with self.assertRaises(WireError):
            self.single.apply(cached, target=self.single.pin, cache=EVENTS + (other,))
        with self.assertRaises(WireError):
            self.start.apply(raw, target=self.single.pin, cache=EVENTS)

    def test_reject_invalid_pins_modes_rows_and_stale_deliveries(self):
        for name in ["A", "1", "/", "a\n", "x" * 49, {}, False]:
            with self.assertRaises(WireError):
                Journal(POLICY, name)
        for target in (None, True, [], self.single.pin.upper(), self.single.pin + "\n", "a" * 63):
            with self.assertRaises(WireError):
                self.empty.apply(self.single.update(), target=target)
        with self.assertRaises(WireError):
            self.single.update(cached=1)
        with self.assertRaises(WireError):
            self.single.apply(self.start.update(), target=self.start.pin)
        head = self.empty.update()
        for row in (
            b"\x80\x00\x00\x00\x01\xff",
            b"\x80\x00\x00\x00\x00",
            b"\x80\x80\x01\x00\x01x",
            b"\x80\x00\x01\x00\x01x",
            b"\x80\x00\x00\x00\x01 ",
        ):
            with self.assertRaises(WireError):
                self.empty.apply(head + row, target=self.start.pin)
        for bad in (bytearray(self.pair.update()), None, b"x" * (8 * 1024 * 1024 + 1)):
            with self.assertRaises(WireError):
                self.empty.apply(bad, target=self.pair.pin)

    def test_inputs_and_returned_boundaries_cannot_change_the_history(self):
        policy = copy.deepcopy(POLICY)
        groups = copy.deepcopy(SINGLE)
        subject = Journal(policy, "desk", EVENTS, boundaries=groups)
        policy.sources.clear()
        groups[0]["events"].clear()
        subject.boundaries[-1]["kind"] = "gap"
        self.assertEqual(subject.boundaries, SINGLE)
        self.assertEqual(subject.update(), self.single.update())
        self.assertEqual(subject.visibility("stock"), self.single.visibility("stock"))
        with self.assertRaises(AttributeError):
            subject.receiver = "other"
        for groups in (
            None,
            [],
            [dict(kind="gap", events=["shelf:1", "van:2", "van:1"])],
            SINGLE * 2,
        ):
            with self.assertRaises(WireError):
                Journal(POLICY, "desk", EVENTS, boundaries=groups)
