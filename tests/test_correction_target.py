"""Read-only correction suggestions need both live permission and user confirmation."""

import unittest
from unittest.mock import Mock

import premisewire as pw
from examples.correction_target_demo import REQUEST, journal


def packet(value):
    return pw.canonical(value).encode()


class CorrectionTargetTests(unittest.TestCase):
    def setUp(self):
        self.current = journal()
        self.grant = dict(pin=self.current.pin, writer="qa", generation=8)
        self.params = dict(writer="qa", latest=lambda: self.grant)
        self.args = self.current, REQUEST, "qa:4"
        self.report = pw.check_correction_target(*self.args, **self.params)
        self.raw = packet(self.report)

    def test_check_does_not_resolve_intent_or_change_history(self):
        before = self.current.update()
        latest = Mock(return_value=self.grant)
        for expected in ("qa:2", None, "qa:4"):
            args = self.current, REQUEST, expected
            report = pw.check_correction_target(*args, writer="qa", latest=latest)
            self.assertEqual(report, dict(self.report, target=expected))
            raw = packet(report)
            self.assertNotIn(b"Linux", raw)
            self.assertNotIn(b"Windows", raw)
            self.assertEqual(
                pw.verify_correction_target(raw, *args, writer="qa", latest=latest), report
            )
        self.assertEqual(latest.call_count, 12)
        self.assertEqual(self.current.update(), before)

    def test_unicode_reference_vector_shared_with_node(self):
        policy, events = pw.parse('wire 1 abc\nsource alice p\nalice:1 + p "📌"\n')
        saved = pw.Journal(
            policy, "room", events, boundaries=[dict(kind="gap", events=["alice:1"])]
        )
        self.assertEqual(
            saved.pin, "8937605a4ae61cdfc1e6290417a1f6fcf4f98478aa5b8eab113aee28ceaac101"
        )
        args = saved, '  बदलें "📆" — Café?  ', "alice:1"
        params = dict(
            writer="alice",
            latest=lambda: dict(pin=saved.pin, writer="alice", generation=2147483647),
        )
        expected = dict(
            format="premisewire/correction-target/1",
            target="alice:1",
            context="ec5be2c9da4f3db13008a55931b1da25e8ed280443407361e2cdb7a99c6921fb",
        )
        self.assertEqual(pw.check_correction_target(*args, **params), expected)
        self.assertEqual(pw.verify_correction_target(packet(expected), *args, **params), expected)

    def test_only_active_assertions_can_be_proposed(self):
        for target in ("qa:1", "qa:3", "qa:5", "qa:2048"):
            with self.subTest(target=target):
                args = self.current, REQUEST, target
                self.assertRaises(pw.WireError, pw.check_correction_target, *args, **self.params)
                self.assertRaises(
                    pw.WireError,
                    pw.verify_correction_target,
                    packet(dict(self.report, target=target)),
                    *args,
                    **self.params,
                )

    def test_strict_arguments_before_permission_checks(self):
        latest = Mock(return_value=self.grant)
        for field, values in {
            "request": ["", "  \u3000", 1, None, "💡" * 513, "\udfff", "x\n", "a\u202e", "b\u2066"],
            "journal": [None, {}, self.current.events],
            "writer": ["unknown", "Qa", 1, None, "qa\n"],
            "proposal": [
                False,
                4,
                [],
                {},
                "qa",
                "release:1",
                "qa:0",
                "qa:04",
                "qa:٤",
                "qa:-1",
                "qa:2049",
                "qa:4\n",
                "qa:4 ",
                "qa:4:4",
                "QA:4",
                "null",
                "",
            ],
        }.items():
            for value in values:
                opts = dict(
                    journal=self.current,
                    request=REQUEST,
                    proposal="qa:4",
                    writer="qa",
                    latest=latest,
                )
                opts[field] = value
                self.assertRaises(pw.WireError, pw.check_correction_target, **opts)
                self.assertRaises(pw.WireError, pw.verify_correction_target, self.raw, **opts)
        latest.assert_not_called()
        pw.check_correction_target(self.current, "💡" * 512, "qa:2", **self.params)

    def test_noncanonical_or_substituted_packets_fail_before_lookup(self):
        fields = [
            dict(self.report, **change)
            for change in [
                dict(extra=1),
                dict(format="other"),
                dict(target="qa:2"),
                dict(target=None),
                dict(context=42),
                dict(context="A" * 64),
                dict(context="a" * 63),
            ]
        ]
        latest = Mock(return_value=self.grant)
        for data in [
            self.raw.decode(),
            bytearray(self.raw),
            b"",
            b" " * 513,
            b"null",
            b"[]",
            b"\xff",
            self.raw + b"\n",
            self.raw.replace(b"qa", rb"\u0071a"),
            b'{"target":"qa:4",' + self.raw[1:],
            *[packet(x) for x in fields],
            *[
                packet({k: v for k, v in self.report.items() if k != field})
                for field in self.report
            ],
        ]:
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_target,
                data,
                *self.args,
                writer="qa",
                latest=latest,
            )
        for proposal in ("qa:2", None):
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_target,
                self.raw,
                self.current,
                REQUEST,
                proposal,
                writer="qa",
                latest=latest,
            )
        latest.assert_not_called()

    def test_context_binds_text_writer_generation_and_publication_order(self):
        events = self.current.events
        grouped = pw.Journal(
            self.current._log.policy,
            self.current.receiver,
            events,
            boundaries=[dict(kind="commit", events=[e.id for e in events])],
        )
        self.assertEqual(grouped.snapshot, self.current.snapshot)
        self.assertNotEqual(grouped.pin, self.current.pin)
        raw = packet(pw.check_correction_target(self.current, REQUEST, None, **self.params))
        for current, request, writer, generation in [
            (self.current, REQUEST + " ", "qa", 8),
            (self.current, REQUEST, "release", 8),
            (self.current, REQUEST, "qa", 9),
            (grouped, REQUEST, "qa", 8),
        ]:
            state = dict(pin=current.pin, writer=writer, generation=generation)
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_target,
                raw,
                current,
                request,
                None,
                writer=writer,
                latest=Mock(return_value=state),
            )

    def test_validate_both_permission_reads_and_snapshot_reused_dict(self):
        for fn, args in [
            (pw.check_correction_target, self.args),
            (pw.verify_correction_target, (self.raw, *self.args)),
        ]:
            for invalid in [
                None,
                {},
                False,
                dict(self.grant, unexpected=1),
                dict(self.grant, pin="0" * 64),
                dict(self.grant, writer="release"),
                *(dict(self.grant, generation=n) for n in (0, True, 1.5, 2147483648, "8", None)),
            ]:
                for samples in ([invalid], [self.grant, invalid]):
                    latest = Mock(side_effect=samples)
                    self.assertRaises(pw.WireError, fn, *args, writer="qa", latest=latest)
                    self.assertEqual(latest.call_count, len(samples))
            reused = self.grant.copy()

            def changing(reused=reused):
                reused["generation"] += 1
                return reused

            self.assertRaises(pw.WireError, fn, *args, writer="qa", latest=changing)
            self.assertEqual(reused["generation"], 10)
            with self.assertRaises(pw.WireError) as raised:
                fn(*args, writer="qa", latest=Mock(side_effect=RuntimeError(REQUEST)))
            self.assertNotIn(REQUEST, str(raised.exception))

    def test_clarification_needs_current_permission_even_with_no_events(self):
        empty = pw.Journal(self.current._log.policy, "desk")
        args = empty, REQUEST, None
        grant = dict(self.grant, pin=empty.pin)
        raw = packet(pw.check_correction_target(*args, writer="qa", latest=lambda: grant))
        self.assertRaises(
            pw.WireError, pw.verify_correction_target, raw, *args, writer="qa", latest=lambda: None
        )
        self.assertRaises(pw.WireError, pw.check_correction_target, *args, **self.params)

        async def asynchronous():
            return grant

        for latest in (None, asynchronous, lambda: None):
            self.assertRaises(
                pw.WireError, pw.check_correction_target, *args, writer="qa", latest=latest
            )
