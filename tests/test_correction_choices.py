"""Permission, display and reply boundaries for writer clarification."""

import unittest
from hashlib import sha256
from unittest.mock import Mock

import premisewire as pw
from premisewire.protocol import _Log

REQUEST = "Please change the Copper print run."
TEXT = """wire 1 checks
source qa copper.fast copper.slow slate
source ops print

qa:1 + copper.fast "Copper print preview."
qa:2 + slate "Print run."
ops:1 + print "Copper print run."
qa:3 - qa:1 "The wrong log."
qa:4 + !copper.fast "Print preview."
qa:5 + copper.slow "Print run run run."
qa:6 + slate "Run preview."
"""
SCOPE = "correction-choices"


def wire(value):
    return pw.canonical(value).encode()


def digest(value):
    return sha256(wire(value)).hexdigest()


def journal(text=TEXT):
    policy, events = pw.parse(text)
    return pw.Journal(
        policy, "desk", events, boundaries=[dict(kind="commit", events=[e.id]) for e in events]
    )


class CorrectionChoicesTests(unittest.TestCase):
    def setUp(self):
        self.current = journal()
        self.grant = dict(pin=self.current.pin, writer="qa", generation=2, scope=SCOPE)
        self.options = dict(writer="qa", view="short", latest=lambda: self.grant)
        self.inputs = self.current, REQUEST
        self.menu = pw.correction_choices(*self.inputs, **self.options)
        self.data = wire(self.menu)
        self.answer = pw.answer_correction_choices(self.data, *self.inputs, "qa:4", **self.options)
        self.raw = wire(self.answer)

    def operations(self):
        return [
            (pw.correction_choices, self.inputs),
            (pw.verify_correction_choices, (self.data, *self.inputs)),
            (pw.answer_correction_choices, (self.data, *self.inputs, "qa:4")),
            (pw.verify_correction_choice, (self.raw, self.data, *self.inputs, "qa:4")),
        ]

    def test_rank_only_eligible_claims_and_bind_exact_packet(self):
        self.assertEqual(
            self.menu,
            dict(
                format="premisewire/correction-choices/1",
                context=digest([self.current.pin, "qa", 2, REQUEST]),
                view="short",
                choices=["qa:5", "qa:4"],
                more=True,
            ),
        )
        self.assertEqual(
            self.answer,
            dict(
                format="premisewire/correction-choice/1", menu=digest(self.menu), selection="qa:4"
            ),
        )
        for value in (b"Copper", b"preview", b"slate", b"qa:1", b"ops:1"):
            self.assertNotIn(value, self.raw + self.data)
        before = self.current.update()
        latest = Mock(return_value=self.grant)
        for fn, args in self.operations():
            fn(*args, **dict(self.options, latest=latest))
        self.assertEqual(latest.call_count, 8)
        self.assertEqual(self.current.update(), before)

    def test_rare_terms_outweigh_recency_and_repetitions(self):
        def top(text):
            return pw.correction_choices(self.current, text, **self.options)["choices"]

        self.assertEqual(top("PREVIEW run FAST"), ["qa:4", "qa:6"])
        self.assertEqual(top("Print print print  print."), ["qa:5", "qa:4"])
        self.assertEqual(top("Please change my result."), ["qa:6", "qa:5"])
        self.assertEqual(top("📌"), ["qa:6", "qa:5"])
        self.assertEqual(top("copPER print print run run"), self.menu["choices"])

    def test_show_all_is_a_new_check_and_every_choice_is_bound_to_its_view(self):
        expanded = dict(self.options, view="all")
        menu = pw.correction_choices(*self.inputs, **expanded)
        self.assertEqual(menu["choices"], ["qa:2", "qa:4", "qa:5", "qa:6"])
        self.assertFalse(menu["more"])
        for data, opts, values in [
            (self.data, self.options, ["qa:5", "qa:4", None, "all"]),
            (wire(menu), expanded, ["qa:2", "qa:4", "qa:5", "qa:6", None]),
        ]:
            for choice in values:
                args = data, *self.inputs, choice
                answer = pw.answer_correction_choices(*args, **opts)
                self.assertEqual(pw.verify_correction_choice(wire(answer), *args, **opts), answer)
                self.assertEqual(answer["selection"], choice)
        self.assertRaises(
            pw.WireError, pw.answer_correction_choices, wire(menu), *self.inputs, "all", **expanded
        )
        self.assertRaises(
            pw.WireError,
            pw.verify_correction_choice,
            self.raw,
            wire(menu),
            *self.inputs,
            "qa:4",
            **expanded,
        )

    def test_hidden_foreign_retired_and_other_invalid_selections_never_reach_reader(self):
        latest = Mock(return_value=self.grant)
        for invalid in (
            "qa:2",
            "qa:6",
            "qa:1",
            "qa:3",
            "ops:1",
            "qa:7",
            "qa:04",
            "qa:4 ",
            "all ",
            "None",
            "",
            False,
            1,
            [],
            {},
        ):
            opts = dict(self.options, latest=latest)
            self.assertRaises(
                pw.WireError, pw.answer_correction_choices, self.data, *self.inputs, invalid, **opts
            )
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_choice,
                self.raw,
                self.data,
                *self.inputs,
                invalid,
                **opts,
            )
        latest.assert_not_called()

    def test_reject_malformed_menu_before_display_permission(self):
        latest = Mock(return_value=self.grant)
        options = dict(self.options, latest=latest)
        bad = [
            self.data.decode(),
            bytearray(self.data),
            b"",
            b"[" * 1025,
            b" " * 131073,
            b"\xff",
            self.data + b"\n",
            b'{"more":true,' + self.data[1:],
            self.data.replace(b"qa:4", rb"qa:\u0034"),
            b"null",
            b"[]",
            b"{}",
        ]
        for change in (
            dict(extra=True),
            dict(format="other"),
            dict(context="A" * 64),
            dict(view="all"),
            dict(more=1),
            dict(choices=None),
            dict(choices=["qa:4"]),
            dict(choices=[{}, []]),
            dict(choices=["qa:4", "qa:4"]),
            dict(choices=["qa:4", "qa:5", "qa:6"]),
            *(
                dict(choices=["qa:4", x])
                for x in ("qa:0", "qa:01", "ops:1", "qa:2049", "qa:٤", "qa:4\n")
            ),
        ):
            bad.append(wire(dict(self.menu, **change)))
        for data in bad:
            self.assertRaises(
                pw.WireError, pw.verify_correction_choices, data, *self.inputs, **options
            )
            self.assertRaises(
                pw.WireError, pw.answer_correction_choices, data, *self.inputs, None, **options
            )
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_choice,
                self.raw,
                data,
                *self.inputs,
                "qa:4",
                **options,
            )
        latest.assert_not_called()

    def test_only_exact_original_reply_bytes_and_selection(self):
        latest = Mock(return_value=self.grant)
        for data in (
            self.raw.decode(),
            bytearray(self.raw),
            b" " * 513,
            self.raw + b"\n",
            wire(dict(self.answer, menu="a" * 64)),
            wire(dict(self.answer, extra=True)),
            wire(dict(self.answer, selection=None)),
            wire(dict(self.answer, selection="qa:5")),
        ):
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_choice,
                data,
                self.data,
                *self.inputs,
                "qa:4",
                **dict(self.options, latest=latest),
            )
        for other in ("qa:5", None, "all"):
            self.assertRaises(
                pw.WireError,
                pw.verify_correction_choice,
                self.raw,
                self.data,
                *self.inputs,
                other,
                **dict(self.options, latest=latest),
            )
        latest.assert_not_called()

    def test_structurally_valid_substitutions_require_full_replay(self):
        for changes in (
            dict(more=False),
            dict(context="1" * 64),
            dict(choices=["qa:4", "qa:5"]),
            dict(choices=["qa:5", "qa:2"]),
            dict(choices=["qa:5", "qa:1"]),
        ):
            changed = dict(self.menu, **changes)
            args = wire(changed), *self.inputs
            self.assertRaises(pw.WireError, pw.verify_correction_choices, *args, **self.options)
            self.assertRaises(
                pw.WireError, pw.answer_correction_choices, *args, "qa:5", **self.options
            )
            forged = wire(dict(self.answer, menu=digest(changed), selection="qa:5"))
            self.assertRaises(
                pw.WireError, pw.verify_correction_choice, forged, *args, "qa:5", **self.options
            )

    def test_same_choices_after_change_do_not_validate_old_menu(self):
        corrected = journal(TEXT + 'qa:7 - qa:6 "Wrong time."\n')
        for current, request, generation in [
            (corrected, REQUEST, 2),
            (self.current, REQUEST + " ", 2),
            (self.current, REQUEST, 3),
        ]:
            grant = dict(self.grant, pin=current.pin, generation=generation)
            opts = dict(self.options, latest=Mock(return_value=grant))
            new = pw.correction_choices(current, request, **opts)
            self.assertEqual(new["choices"], self.menu["choices"])
            self.assertNotEqual(new["context"], self.menu["context"])
            args = self.data, current, request
            self.assertRaises(pw.WireError, pw.verify_correction_choices, *args, **opts)
            self.assertRaises(pw.WireError, pw.answer_correction_choices, *args, "qa:4", **opts)
            self.assertRaises(
                pw.WireError, pw.verify_correction_choice, self.raw, *args, "qa:4", **opts
            )

    def test_grants_must_authorize_display_and_remain_current(self):
        target_grant = {k: v for k, v in self.grant.items() if k != "scope"}
        self.assertRaises(
            pw.WireError,
            pw.check_correction_target,
            *self.inputs,
            "qa:4",
            writer="qa",
            latest=lambda: self.grant,
        )
        for fn, args in self.operations():
            for bad in (
                None,
                [],
                target_grant,
                dict(self.grant, extra=1),
                dict(self.grant, scope="correction-target"),
                dict(self.grant, pin="0" * 64),
                dict(self.grant, writer="ops"),
                *(dict(self.grant, generation=x) for x in (0, 2147483648, True, 2.0, "2")),
            ):
                for samples in ([bad], [self.grant, bad]):
                    latest = Mock(side_effect=samples)
                    self.assertRaises(pw.WireError, fn, *args, **dict(self.options, latest=latest))
                    self.assertEqual(latest.call_count, len(samples))
            state = self.grant.copy()

            def changing(state=state):
                state["generation"] += 1
                return state

            self.assertRaises(pw.WireError, fn, *args, **dict(self.options, latest=changing))
            self.assertEqual(state["generation"], 4)
            with self.assertRaises(pw.WireError) as error:
                fn(*args, **dict(self.options, latest=Mock(side_effect=RuntimeError(REQUEST))))
            self.assertNotIn(REQUEST, str(error.exception))

    def test_empty_small_and_maximum_menus(self):
        writer = "q" * 48
        policy = pw.Policy("tiny", {writer: ("item",)}, ())
        log = _Log(policy)
        for n in [0, 1, 2, 2048]:
            while len(log.by_id) < n:
                log.issue(writer, "assert", "item", "Active.")
            j = pw.Journal(
                policy,
                "desk",
                log.by_id.values(),
                boundaries=[dict(kind="commit", events=list(log.by_id))] if n else [],
            )
            state = dict(self.grant, pin=j.pin, writer=writer, generation=2147483647)
            args = j, "📌" * 512
            for view in ("all", "short"):
                opts = dict(writer=writer, view=view, latest=Mock(return_value=state))
                menu = pw.correction_choices(*args, **opts)
                self.assertEqual(len(menu["choices"]), n if view == "all" else min(n, 2))
                self.assertEqual(menu["more"], view == "short" and n > 2)
                selection = f"{writer}:{n}" if n else None
                reply = pw.answer_correction_choices(wire(menu), *args, selection, **opts)
                pw.verify_correction_choice(wire(reply), wire(menu), *args, selection, **opts)
                if not menu["more"]:
                    self.assertRaises(
                        pw.WireError, pw.answer_correction_choices, wire(menu), *args, "all", **opts
                    )

    def test_invalid_context_and_modes(self):
        latest = Mock(return_value=self.grant)
        for view in ("full", None, "ALL", [], 1):
            self.assertRaises(
                pw.WireError,
                pw.correction_choices,
                *self.inputs,
                writer="qa",
                view=view,
                latest=latest,
            )
        for request in ("", None, "blank\n", "\udfff", "📌" * 513):
            self.assertRaises(
                pw.WireError,
                pw.correction_choices,
                self.current,
                request,
                **dict(self.options, latest=latest),
            )
        self.assertRaises(
            pw.WireError,
            pw.correction_choices,
            *self.inputs,
            **dict(self.options, writer="unknown", latest=latest),
        )
        latest.assert_not_called()
