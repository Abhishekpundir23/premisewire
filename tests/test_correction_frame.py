"""PWS1 layout, canonical boundaries and the distinction between decoding and verification."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import premisewire as pw
from examples.correction_choices_demo import REQUEST
from examples.correction_expansion_demo import Reader, encode

DIGEST = "00ab11ff" * 8
ROUTE = dict(conversation="q", stage="short")


def envelope(choice, stage="short", name="q", digest=DIGEST):
    if stage == "expanded":
        reply = dict(format="premisewire/expanded-choice/1", display=digest, selection=choice)
    else:
        reply = dict(format="premisewire/correction-choice/1", menu=digest, selection=choice)
    return encode(
        dict(
            format="premisewire/correction-submission/1",
            conversation=name,
            stage=stage,
            reply=reply,
        )
    )


class CorrectionFrameTests(unittest.TestCase):
    def test_fixed_vectors_include_full_digest_and_network_byte_order(self):
        for stage, choice, prefix, suffix in (
            ("short", None, "50575331000171", "00"),
            ("short", "all", "50575331000171", "ff"),
            ("short", "qa:1", "50575331000171", "0271610001"),
            ("all", "a:258", "50575331010171", "01610102"),
            ("expanded", "qa:2048", "50575331020171", "0271610800"),
        ):
            original = envelope(choice, stage)
            frame = bytes.fromhex(prefix + DIGEST + suffix)
            route = dict(ROUTE, stage=stage)
            self.assertEqual(pw.pack_correction_submission(original, **route), frame)
            self.assertEqual(pw.unpack_correction_submission(frame, **route), original)

    def test_round_trip_and_bounds_including_every_writer_length(self):
        lengths = set()
        for size in range(1, 49):
            name = ("a" + "bc_8-" * 10)[:size]
            for stage in ("short", "all", "expanded"):
                route = dict(conversation=name, stage=stage)
                for choice in (None, name + ":1", name + ":2048"):
                    raw = envelope(choice, stage, name, "ff" * 32)
                    data = pw.pack_correction_submission(raw, **route)
                    lengths.add(len(data))
                    self.assertEqual(pw.unpack_correction_submission(data, **route), raw)
        self.assertEqual((min(lengths), max(lengths)), (40, 137))

    def test_only_exact_canonical_envelopes_are_packed(self):
        raw = envelope("qa:1")
        bad = [
            raw + b" ",
            b'{"reply":null,' + raw[1:],
            raw.replace(b"qa:1", rb"qa:\u0031"),
            raw.replace(b"qa:1", b"qa:01"),
            raw.replace(b"qa:1", b"qa:2049"),
            raw.replace(b"00ab", b"00AB"),
            raw.replace(b"short", b"all"),
            raw.replace(b'"qa:1"', b"false"),
            b'{"extra":1,' + raw[1:],
            pw.read_correction_submission(raw, **ROUTE),
        ]
        for value in bad:
            self.assertRaises(pw.WireError, pw.pack_correction_submission, value, **ROUTE)

    def test_wrong_route_or_codec_and_wrong_byte_types(self):
        raw = envelope("qa:1")
        frame = pw.pack_correction_submission(raw, **ROUTE)
        for fn, value, other, limit in (
            (pw.pack_correction_submission, raw, frame, 1024),
            (pw.unpack_correction_submission, frame, raw, 137),
        ):
            for bad in (
                None,
                [],
                {},
                value.decode("latin1"),
                memoryview(value),
                bytearray(value),
                b"",
                other,
                b"x" * (limit + 1),
            ):
                self.assertRaises(pw.WireError, fn, bad, **ROUTE)
            for key in ROUTE:
                for x in ("", "Q", "other", "all", "q\n", None, False, 1, [], {}):
                    self.assertRaises(pw.WireError, fn, value, **(ROUTE | {key: x}))

    def test_no_truncation_padding_or_concatenation(self):
        for choice in (None, "all", "qa:1"):
            data = pw.pack_correction_submission(envelope(choice), **ROUTE)
            for count in range(len(data)):
                self.assertRaises(
                    pw.WireError, pw.unpack_correction_submission, data[:count], **ROUTE
                )
            for extra in (b"\0", b"\xff", data):
                self.assertRaises(
                    pw.WireError, pw.unpack_correction_submission, data + extra, **ROUTE
                )

    def test_selector_lengths_names_and_integer_ranges(self):
        data = pw.pack_correction_submission(envelope("qa:1"), **ROUTE)
        for i, new in (
            (0, 0xD0),
            (3, 50),
            (4, 1),
            (4, 3),
            (5, 0),
            (5, 2),
            (5, 49),
            (6, 0xF1),
            (39, 0),
            (39, 1),
            (39, 3),
            (39, 255),
            (40, 0xF1),
            (41, 10),
            (41, 58),
        ):
            changed = data[:i] + bytes([new]) + data[i + 1 :]
            self.assertRaises(pw.WireError, pw.unpack_correction_submission, changed, **ROUTE)
        for tag in range(49, 255):
            self.assertRaises(
                pw.WireError, pw.unpack_correction_submission, data[:39] + bytes([tag]), **ROUTE
            )
        for tail in (
            b"\x01",
            b"\x01a\x00\x00",
            b"\x01a\x08\x01",
            b"\x01a\xff\xff",
            b"\x01A\x00\x01",
            b"\x31" + b"a" * 49 + b"\x00\x01",
        ):
            self.assertRaises(
                pw.WireError, pw.unpack_correction_submission, data[:39] + tail, **ROUTE
            )
        for stage in ("all", "expanded"):
            route = dict(ROUTE, stage=stage)
            good = pw.pack_correction_submission(envelope(None, stage), **route)
            self.assertRaises(
                pw.WireError, pw.unpack_correction_submission, good[:-1] + b"\xff", **route
            )

    def test_changed_digest_or_other_legal_id_still_requires_queue_verification(self):
        host = Reader()
        inputs = host.current, REQUEST
        opts = dict(host.access, view="short")
        menu = encode(pw.correction_choices(*inputs, **opts))
        reply = encode(pw.answer_correction_choices(menu, *inputs, "qa:4", **opts))
        packet = encode(pw.correction_submission(reply, **ROUTE))
        frame = pw.pack_correction_submission(packet, **ROUTE)
        queue = pw.CorrectionQueue.create(
            Path(self.enterContext(TemporaryDirectory())) / "queue.db"
        )
        queue.register("q", menu, *inputs, **opts)
        for bad in (frame[:7] + bytes([frame[7] ^ 1]) + frame[8:], frame[:-1] + b"\x05"):
            other = pw.unpack_correction_submission(bad, **ROUTE)
            self.assertNotEqual(other, packet)
            self.assertRaises(
                pw.WireError, queue.submit, other, *inputs, "qa:4", **ROUTE, **host.access
            )
        self.assertEqual(queue.entries(), [])
        result = queue.submit(packet, *inputs, "qa:4", **ROUTE, **host.access)
        self.assertEqual(result["outcome"], "recorded")
        self.assertEqual(queue.entries()[0]["selection"], "qa:4")
