"""Canonical private delivery envelopes and independent routing inputs."""

import unittest

import premisewire as pw


def wire(value):
    return pw.canonical(value).encode()


def example(stage, selection="qa:2"):
    if stage == "expanded":
        return dict(format="premisewire/expanded-choice/1", display="a" * 64, selection=selection)
    return dict(format="premisewire/correction-choice/1", menu="b" * 64, selection=selection)


class SubmissionTests(unittest.TestCase):
    def test_round_trip_all_legal_shapes_and_boundary_names(self):
        name = "a" + "_-8" * 15 + "aa"
        self.assertEqual(len(name), 48)
        for stage in ("short", "all", "expanded"):
            route = dict(conversation=name, stage=stage)
            for selected in (None, "a:1", name + ":2048", *(["all"] if stage == "short" else [])):
                value = example(stage, selected)
                raw = wire(value)
                packet = pw.correction_submission(raw, **route)
                self.assertEqual(
                    packet, dict(format="premisewire/correction-submission/1", **route, reply=value)
                )
                self.assertLessEqual(len(wire(packet)), 1024)
                self.assertEqual(pw.read_correction_submission(wire(packet), **route), raw)

    def test_host_must_supply_matching_route(self):
        route = dict(conversation="booking", stage="short")
        raw = wire(example("short"))
        packet = wire(pw.correction_submission(raw, **route))
        for change in (dict(conversation="other"), dict(stage="all"), dict(stage="expanded")):
            self.assertRaises(
                pw.WireError, pw.read_correction_submission, packet, **(route | change)
            )
        for field in route:
            for x in (None, False, 0, {}, "A", "a\n", "", ["short"], "a" * 49, "1test", "a.b", "é"):
                changed = route | {field: x}
                self.assertRaises(pw.WireError, pw.correction_submission, raw, **changed)
                self.assertRaises(pw.WireError, pw.read_correction_submission, packet, **changed)

    def test_not_a_general_packet_wrapper(self):
        for stage in ("short", "all", "expanded"):
            route = dict(conversation="q", stage=stage)
            legal = example(stage)
            key = "display" if stage == "expanded" else "menu"
            for item in [
                None,
                [],
                {},
                dict(legal, extra=True),
                dict(legal, format="private"),
                example("short" if stage == "expanded" else "expanded"),
                {k: v for k, v in legal.items() if k != "selection"},
                *(dict(legal, **{key: d}) for d in (False, {}, None, "a" * 63, "G" * 64, "A" * 64)),
                *(
                    example(stage, x)
                    for x in (
                        True,
                        0,
                        "",
                        [],
                        {},
                        "1:1",
                        "qa:01",
                        "a:1:2",
                        "qa:٤",
                        "qa:0",
                        "qa:2049",
                        "a" * 49 + ":1",
                        "qa:2\n",
                        "a.b:2",
                        *(["all"] if stage != "short" else []),
                    )
                ),
            ]:
                self.assertRaises(pw.WireError, pw.correction_submission, wire(item), **route)
                packet = dict(format="premisewire/correction-submission/1", **route, reply=item)
                self.assertRaises(
                    pw.WireError, pw.read_correction_submission, wire(packet), **route
                )

    def test_exact_canonical_bytes_only(self):
        route = dict(conversation="q", stage="short")
        raw = wire(example("short"))
        envelope = pw.correction_submission(raw, **route)
        packet = wire(envelope)
        for fn, data, limit in (
            (pw.correction_submission, raw, 512),
            (pw.read_correction_submission, packet, 1024),
        ):
            for bad in [
                None,
                b"",
                data.decode(),
                bytearray(data),
                memoryview(data),
                b"\xff",
                b"x" * (limit + 1),
                data + b"\n",
                b'{"format":"anything",' + data[1:],
                data.replace(b"qa:2", rb"qa:\u0032"),
            ]:
                self.assertRaises(pw.WireError, fn, bad, **route)
        for change in [dict(extra=0), dict(format="other"), dict(reply=raw.decode())]:
            self.assertRaises(
                pw.WireError, pw.read_correction_submission, wire(envelope | change), **route
            )
