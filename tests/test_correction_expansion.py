"""In-place expansion must bind both stages and preserve every eligible row."""

import unittest
from hashlib import sha256
from unittest.mock import Mock

import premisewire as pw
from premisewire.protocol import _Log

REQUEST = "  बदलें 📆 Copper print run.  "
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


def wire(obj):
    return pw.canonical(obj).encode()


def journal(text):
    policy, events = pw.parse(text)
    return pw.Journal(
        policy, "desk", events, boundaries=[dict(kind="commit", events=[e.id]) for e in events]
    )


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.log = journal(TEXT)
        self.grant = dict(pin=self.log.pin, writer="qa", generation=2, scope="correction-choices")
        self.options = dict(writer="qa", latest=lambda: self.grant)
        short = dict(self.options, view="short")
        self.menu = wire(pw.correction_choices(self.log, REQUEST, **short))
        self.more = wire(pw.answer_correction_choices(self.menu, self.log, REQUEST, "all", **short))
        self.opening = self.menu, self.more, self.log, REQUEST
        self.local = pw.expand_correction_choices(*self.opening, **self.options)
        self.display = wire(self.local)
        self.args = self.display, *self.opening, "qa:2"
        self.reply = wire(pw.answer_expanded_choices(*self.args, **self.options))

    def operations(self):
        return [
            (pw.expand_correction_choices, (self.menu, self.more), ()),
            (pw.answer_expanded_choices, (self.display, self.menu, self.more), ("qa:2",)),
            (
                pw.verify_expanded_choice,
                (self.reply, self.display, self.menu, self.more),
                ("qa:2",),
            ),
        ]

    def test_shared_unicode_vector_and_every_explicit_answer(self):
        before = self.log.update()
        self.assertEqual(
            self.local,
            dict(
                format="premisewire/correction-expansion/1",
                parent="b53be0e40f33c27612ad440ae5a66bd821582f41ba5f085cbd75e2a1dad78dbd",
                choices=["qa:5", "qa:4", "qa:2", "qa:6"],
            ),
        )
        for selection in [*self.local["choices"], None]:
            args = self.display, *self.opening, selection
            result = pw.answer_expanded_choices(*args, **self.options)
            self.assertEqual(
                result,
                dict(
                    format="premisewire/expanded-choice/1",
                    display="4d469fed13f519504ac594b7a924a87bcd17af91c1975dcb25739b3e5748e0e1",
                    selection=selection,
                ),
            )
            self.assertEqual(pw.verify_expanded_choice(wire(result), *args, **self.options), result)
            for text in (b"print", b"copper", b"slate", b"ops:1", b"qa:1", b"qa:3"):
                self.assertNotIn(text, self.display + wire(result))
        self.assertEqual(self.log.update(), before)

    def test_live_samples_including_renewal_between_stable_views(self):
        for fn, packets, last in self.operations():
            args = *packets, self.log, REQUEST, *last
            reader = Mock(return_value=self.grant)
            fn(*args, writer="qa", latest=reader)
            self.assertEqual(reader.call_count, 4)
            for position in range(4):
                for bad in (
                    None,
                    dict(self.grant, scope="correction-target"),
                    dict(self.grant, generation=True),
                    RuntimeError(REQUEST),
                ):
                    latest = Mock(side_effect=[self.grant] * position + [bad])
                    with self.assertRaises(pw.WireError) as error:
                        fn(*args, writer="qa", latest=latest)
                    self.assertNotIn(REQUEST, str(error.exception))
                    self.assertEqual(latest.call_count, position + 1)
            for when in (0, 1, 2, 3):
                state = self.grant.copy()
                values = iter([2] * when + [3] * (4 - when))

                def renewed(state=state, values=values):
                    state["generation"] = next(values)
                    return state

                self.assertRaises(pw.WireError, fn, *args, writer="qa", latest=renewed)

    def test_changed_inputs_can_preserve_ids_but_never_the_same_display(self):
        changed = journal(TEXT + 'ops:2 + print "Another run."\n')
        for log, request in [(changed, REQUEST), (self.log, REQUEST + " ")]:
            opts = dict(self.options, latest=Mock(return_value=dict(self.grant, pin=log.pin)))
            menu = wire(pw.correction_choices(log, request, view="short", **opts))
            action = wire(
                pw.answer_correction_choices(menu, log, request, "all", view="short", **opts)
            )
            local = pw.expand_correction_choices(menu, action, log, request, **opts)
            self.assertEqual(local["choices"], self.local["choices"])
            self.assertNotEqual(local["parent"], self.local["parent"])
            for fn, packets, last in self.operations():
                self.assertRaises(pw.WireError, fn, *packets, log, request, *last, **opts)
            self.assertRaises(
                pw.WireError,
                pw.verify_expanded_choice,
                self.reply,
                wire(local),
                menu,
                action,
                log,
                request,
                "qa:2",
                **opts,
            )

    def test_exact_bytes_order_and_bounds_before_grant_lookup(self):
        reader = Mock(return_value=self.grant)
        for fn, packets, last in self.operations():
            for index, raw in enumerate(packets):
                limit = 131072 if raw == self.display else 512
                bad = [
                    None,
                    bytearray(raw),
                    raw.decode(),
                    b"",
                    b"x" * (limit + 1),
                    b"\xff",
                    b"{}",
                    b'{"extra":true,' + raw[1:],
                    b'{"format":"x",' + raw[1:],
                    raw + b"\n",
                    *[p for p in (self.menu, self.more, self.display, self.reply) if p != raw],
                ]
                for value in bad:
                    args = (
                        *packets[:index],
                        value,
                        *packets[index + 1 :],
                        self.log,
                        REQUEST,
                        *last,
                    )
                    self.assertRaises(pw.WireError, fn, *args, writer="qa", latest=reader)
        reader.assert_not_called()

    def test_non_expanding_actions_cannot_start_a_second_question(self):
        reader = Mock(return_value=self.grant)
        short = dict(self.options, view="short")
        for pick in (None, "qa:4", "qa:5"):
            raw = wire(pw.answer_correction_choices(self.menu, self.log, REQUEST, pick, **short))
            self.assertRaises(
                pw.WireError,
                pw.expand_correction_choices,
                self.menu,
                raw,
                self.log,
                REQUEST,
                writer="qa",
                latest=reader,
            )
        full = wire(pw.correction_choices(self.log, REQUEST, view="all", **self.options))
        self.assertRaises(
            pw.WireError,
            pw.expand_correction_choices,
            full,
            self.more,
            self.log,
            REQUEST,
            writer="qa",
            latest=reader,
        )
        reader.assert_not_called()

    def test_reordered_or_malformed_display_and_invalid_picks_before_lookup(self):
        reader = Mock(return_value=self.grant)
        opts = dict(writer="qa", latest=reader)
        rows = self.local["choices"]
        for choices in (
            None,
            rows[:2],
            rows[1::-1] + rows[2:],
            rows[:2] + rows[3:1:-1],
            *(rows[:3] + [x] for x in (None, {}, False, "qa:2", "qa:05", "qa:2049", "ops:1")),
        ):
            data = wire(dict(self.local, choices=choices))
            self.assertRaises(
                pw.WireError, pw.answer_expanded_choices, data, *self.opening, None, **opts
            )
        for choice in ("all", "qa:1", "qa:3", "qa:7", "ops:1", False, 1, "", [], {}):
            self.assertRaises(
                pw.WireError,
                pw.answer_expanded_choices,
                self.display,
                *self.opening,
                choice,
                **opts,
            )
        for choice in ("qa:4", None):
            self.assertRaises(
                pw.WireError,
                pw.verify_expanded_choice,
                self.reply,
                self.display,
                *self.opening,
                choice,
                **opts,
            )
        reader.assert_not_called()

    def test_replay_checks_complete_membership_even_for_none_with_matching_digest(self):
        for tail in (["qa:2"], ["qa:1", "qa:2"], ["qa:2", "qa:3"], ["qa:2", "qa:7"]):
            data = wire(dict(self.local, choices=self.local["choices"][:2] + tail))
            raw = wire(
                dict(
                    format="premisewire/expanded-choice/1",
                    display=sha256(data).hexdigest(),
                    selection=None,
                )
            )
            args = data, *self.opening, None
            self.assertRaises(pw.WireError, pw.answer_expanded_choices, *args, **self.options)
            self.assertRaises(pw.WireError, pw.verify_expanded_choice, raw, *args, **self.options)

    def test_small_and_largest_journals_numeric_order(self):
        writer = "w" * 48
        policy = pw.Policy("large", {writer: ("p",)}, ())
        log = _Log(policy)
        for n in (0, 1, 2, 3, 2048):
            while len(log.by_id) < n:
                log.issue(writer, "assert", "p", "same")
            ids = list(log.by_id)
            j = pw.Journal(
                policy,
                "room",
                log.by_id.values(),
                boundaries=[dict(kind="commit", events=ids)] if ids else [],
            )
            opts = dict(
                writer=writer,
                latest=Mock(
                    return_value=dict(self.grant, writer=writer, pin=j.pin, generation=2147483647)
                ),
            )
            menu = wire(pw.correction_choices(j, REQUEST, view="short", **opts))
            more = wire(
                dict(
                    format="premisewire/correction-choice/1",
                    menu=sha256(menu).hexdigest(),
                    selection="all",
                )
            )
            inputs = menu, more, j, REQUEST
            if n <= 2:
                self.assertRaises(pw.WireError, pw.expand_correction_choices, *inputs, **opts)
                continue
            display = pw.expand_correction_choices(*inputs, **opts)
            self.assertEqual(display["choices"], ids[-1:-3:-1] + ids[:-2])
            self.assertLessEqual(len(wire(display)), 131072)
            args = wire(display), *inputs, ids[0]
            reply = wire(pw.answer_expanded_choices(*args, **opts))
            self.assertLessEqual(max(map(len, (menu, more, reply))), 512)
            self.assertEqual(pw.verify_expanded_choice(reply, *args, **opts)["selection"], ids[0])
