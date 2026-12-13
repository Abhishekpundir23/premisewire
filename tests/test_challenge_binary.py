"""PWQ1/PWW1 structure and exact bounds independent of challenge semantics."""

import unittest

from premisewire import WireError
from premisewire.challenge_binary import pack_challenge, unpack_challenge


def request(**changes):
    return (
        dict(
            format="premisewire/challenge/1",
            case="r",
            claim={"status": "unknown"},
            ask=[0, 15],
            seal="a5" * 32,
        )
        | changes
    )


def reply(**changes):
    return (
        dict(
            format="premisewire/witness/1",
            request="12" * 32,
            after="23" * 32,
            attempt=3,
            changed=32769,
            rows=[[45, "completed", "success"], [None, "missing", None]],
        )
        | changes
    )


class ChallengeBinary(unittest.TestCase):
    def test_golden_wire_and_all_proposal_shapes(self):
        q = b"PWQ1" + b"\xa5" * 32 + b"\x80\x01\x03r"
        w = (
            b"PWW1"
            + b"\x12" * 32
            + b"\x23" * 32
            + b"\x00" * 7
            + b"\x03\x80\x01\x02\x06"
            + b"\x00" * 7
            + b"\x2d\x00"
        )
        for obj, wire in ((request(), q), (reply(), w)):
            self.assertEqual(pack_challenge(obj), wire)
            self.assertEqual(unpack_challenge(wire), obj)
            for length in range(len(wire)):
                with self.assertRaises(WireError):
                    unpack_challenge(wire[:length])
        for flags in range(256):
            packet = q[:38] + bytes([flags]) + q[39:]
            if 1 <= flags <= 11:
                self.assertEqual(pack_challenge(unpack_challenge(packet)), packet)
            else:
                with self.assertRaises(WireError):
                    unpack_challenge(packet)

    def test_all_tags_and_largest_valid_identifiers(self):
        rows = [[None, "missing", None]]
        for status in ("requested", "pending", "waiting", "queued", "in_progress"):
            rows.append([len(rows), status, None])
        for outcome in ("success", "failure", "timed_out", "skipped", "n", "a" * 64):
            rows.append([2**53 - len(rows), "completed", outcome])
        obj = reply(attempt=2**53 - 1, changed=65535, rows=rows)
        self.assertEqual(unpack_challenge(pack_challenge(obj)), obj)
        longest = request(case="a" * 48, ask=list(range(16)))
        self.assertEqual(unpack_challenge(pack_challenge(longest)), longest)

    def test_malformed_structures_are_rejected(self):
        for obj in [
            None,
            {},
            request(claim={}),
            request(ask=[15, 0]),
            request(ask=[True]),
            request(case="bad.name"),
            request(case="a" * 49),
            request(seal="A" * 64),
            reply(changed=1),
            reply(changed=65536),
            reply(attempt=True),
            reply(attempt=2**53),
            reply(rows=[[False, "completed", "success"]]),
            reply(rows=[[1, "queued", ""]]),
            reply(rows=[[None, "missing", ""]]),
            reply(rows=[[1, "completed", "a" * 65]]),
            reply(rows=[[1, "completed", "x-y"]]),
            reply(rows=[[None, None]]),
            reply(extra=None),
        ]:
            with self.subTest(obj=obj), self.assertRaises(WireError):
                pack_challenge(obj)

    def test_no_alternate_encoding_for_success_or_trailing_bytes(self):
        packet = pack_challenge(reply(rows=[[1, "completed", "success"]]))
        header = packet[:79]
        id_bytes = packet[80:]
        for bad in (
            packet + b"\n",
            packet[:-1],
            b"PWQ1" + b"\x00" * 39,
            pack_challenge(request()) + b"\xff",
            b"PWW1" * 5000,
            header + b"\x0f" + id_bytes + b"success",
            header + b"\x09" + id_bytes + b"\xff",
            header + b"\x49" + id_bytes + b"a" * 65,
            header + b"\x06" + b"\xff" * 8,
            header + b"\x09" + id_bytes,
            header + b"\x06" + b"\x00" * 8,
        ):
            with self.assertRaises(WireError):
                unpack_challenge(bad)
