"""Partial writer histories must preserve every save and the independent target."""

import shutil
import unittest
from dataclasses import replace
from unittest.mock import patch

from experiments.journal_partial import receive
from experiments.journal_partial.replay import archive, shipment
from experiments.journal_prefix import study
from experiments.journal_prefix.timing import workload
from premisewire import Journal, WireError, canonical, cursor, pack, parse
from premisewire.protocol import _Log


def faults(packet):
    for offset in range(len(packet)):
        yield packet[:offset]
        yield packet[:offset] + bytes([packet[offset] ^ 1]) + packet[offset + 1 :]
    yield packet + b"\0"


class PrefixTest(unittest.TestCase):
    def setUp(self):
        self.policy, self.before, self.end = shipment("gap")
        self.local = archive(self.policy, [e for e in self.end.events if e.agent == "dock"])
        self.request = self.before.inventory(self.local)
        self.frame, self.suffix = self.end.supply(self.before, self.request)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js 22 or later")
    def test_independent_readers_and_two_valid_corrections(self):
        self.assertEqual(
            study(),
            {
                "deliveries": 162,
                "with_suffix": 99,
                "refusals_per_reader": 1890,
                "pickup": {"receipt": True, "shelf": False},
                "digest": "395c6b533e2f36db66bd946290bce09084ea20e0a5149bb04cd33af50dd65abf",
            },
        )

    def test_every_cut_and_single_low_bit_change_fails_on_delivery_and_retry(self):
        for saved in self.before, self.end:
            original = saved.update()
            for field in "frame", "suffix":
                for altered in faults(getattr(self, field)):
                    frame = altered if field == "frame" else self.frame
                    suffix = altered if field == "suffix" else self.suffix
                    with self.assertRaises(WireError):
                        saved.apply_partial(
                            frame, local=self.local, suffix=suffix, target=self.end.pin
                        )
                    with self.assertRaises(WireError):
                        receive(saved, self.local, frame, suffix, self.end.pin)
            self.assertEqual(saved.update(), original)

    def test_canonical_advancing_inventory_and_exact_opening(self):
        old = canonical(cursor(self.policy, self.before.events)).encode()
        bad = (
            old,
            self.request + b" ",
            b" " * 8193,
            b"[]",
            b'{"dock":[true,"x"]}',
            self.request[:-1] + b"," + self.request[1:],
            None,
            bytearray(self.request),
        )
        for request in bad:
            with self.assertRaises(WireError):
                self.end.supply(self.before, request)
        with self.assertRaises(WireError):
            self.end.supply(archive(self.policy, self.before.events), self.request)
        with self.assertRaises(WireError):
            self.before.supply(self.before, self.request)
        self.assertEqual(self.end.inventory(self.local), b"{}")

    def test_reject_unused_shorter_fork_and_foreign_policy(self):
        changed = replace(self.local.events[0], evidence="Other bay")
        other, _ = parse("wire 1 other\nsource dock blocked\n")
        for invalid in (archive(self.policy, [changed]), Journal(other, "warehouse"), [], None):
            with self.assertRaises(WireError):
                self.end.inventory(invalid)
            with self.assertRaises(WireError):
                self.end.apply_partial(
                    self.frame, local=invalid, suffix=self.suffix, target=self.end.pin
                )
        with self.assertRaises(WireError):
            self.end.supply(self.before, self.before.inventory(archive(self.policy, [changed])))

    def test_no_redundant_or_unsolicited_packet(self):
        frame, suffix = self.end.supply(self.before, self.before.inventory(self.end))
        self.assertEqual(suffix, b"")
        extra = pack(self.policy, self.end.events, since=cursor(self.policy, self.end.events))
        for saved in self.before, self.end:
            for packet in (extra, self.suffix, None, False):
                with self.assertRaises(WireError):
                    saved.apply_partial(frame, local=self.end, suffix=packet, target=self.end.pin)
            with self.assertRaises(WireError):
                saved.apply_partial(
                    self.end.update(self.before.pin),
                    local=self.local,
                    suffix=self.suffix,
                    target=self.end.pin,
                )

    def test_full_history_replays_only_new_events_once(self):
        before, end, build = workload(2016, "tiny")
        local = build()
        original = before.update(), local.update()
        calls = []
        append = _Log.append

        def observed(log, event):
            calls.append(event)
            return append(log, event)

        with patch.object(_Log, "append", observed):
            frame, suffix = end.supply(before, before.inventory(local))
            self.assertEqual(calls, [])
            saved = before.apply_partial(frame, local=local, suffix=suffix, target=end.pin)
            self.assertEqual(calls, list(end.events[2016:]))
            calls.clear()
            self.assertIs(
                saved.apply_partial(frame, local=local, suffix=suffix, target=end.pin), saved
            )
            self.assertEqual(calls, [])
        self.assertEqual(saved.update(), end.update())
        self.assertEqual(original, (before.update(), local.update()))
