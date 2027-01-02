"""The first positions must keep their meaning when the desk adds other reports."""

import unittest
from contextlib import ExitStack
from hashlib import sha256
from itertools import chain, repeat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

import premisewire as pw
from examples.report_menu_demo import Desk, wire

HOST = (
    "River Taxi Hours",
    "Lake Ferry East Trips",
    "Waterfront Parking Fees",
    "Lake Ferry West Trips",
)
DISPLAY = (HOST[1], HOST[3], HOST[0], HOST[2])
HIDDEN = "Lake Ferry Island Trips"


class AppendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = cls.enterClassContext(ExitStack())
        root = Path(stack.enter_context(TemporaryDirectory()))
        desk = Desk(root, stack, (*HOST, HIDDEN))
        cls.catalog = desk.catalog
        cls.layout = desk.layout
        cls.readers = {k: desk.resolve(k) for k, _ in desk.catalog[:-1]}
        cls.current = desk.source.journal("desk")
        cls.state = desk.latest()
        desk.source.record("audit", "assert", "!" + desk.goals[0], "Disputed taxi hours.")
        cls.updated = desk.source.journal("desk")

    def context(self, state, current):
        panel = pw.correction_panel(
            self.layout, current, latest=state.copy, resolve=self.readers.__getitem__
        )
        return dict(
            question="Lake ferry trips? ⛴",
            request_id="ab" * 16,
            panel=wire(panel),
            current=current,
            catalog=self.catalog,
            latest=state.copy,
            resolve=self.resolve,
        )

    def setUp(self):
        self.resolve = Mock(side_effect=self.readers.__getitem__)
        self.args = self.context(self.state, self.current)
        self.focus = wire(pw.report_focus(**self.args))
        self.packet = pw.append_reports(self.focus, **self.args)
        self.added = wire(self.packet)
        self.resolve.reset_mock()

    def tearDown(self):
        self.assertNotIn(call(self.catalog[-1][0]), self.resolve.call_args_list)

    def refused(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current report unavailable\.$")

    def reject_view(self, focus, args):
        with self.refused():
            pw.append_reports(focus, **args)
        for choice in ((1, DISPLAY[0]), None):
            with self.refused():
                pw.answer_append(focus, self.added, choice, **args)

    def test_only_new_names_are_transmitted_in_original_relative_order(self):
        self.assertEqual(
            self.packet,
            dict(
                format="premisewire/report-append/1",
                focus=sha256(self.focus).hexdigest(),
                labels=[HOST[0], HOST[2]],
            ),
        )
        self.assertEqual(pw.report_focus(**self.args)["rows"], ["East", "West"])
        self.assertEqual(pw.expand_report(self.focus, **self.args)["labels"], list(HOST))
        with self.refused():
            pw.answer_focus(self.focus, HOST[0], **self.args)
        self.assertIsNone(pw.answer_append(self.focus, self.added, None, **self.args))

    def test_all_original_and_added_slots_require_their_own_full_name(self):
        for slot, name in enumerate(DISPLAY, 1):
            with self.subTest(slot=slot):
                result = pw.answer_append(self.focus, self.added, (slot, name), **self.args)
                self.assertEqual(
                    result, dict(label=name, status="supported", support=1, opposition=0)
                )
                for other in (*DISPLAY, HIDDEN, "East", name.lower()):
                    if other != name:
                        with self.subTest(other=other), self.refused():
                            pw.answer_append(self.focus, self.added, (slot, other), **self.args)

    def test_partial_view_without_a_heading_preserves_nested_names(self):
        catalog = list(self.catalog)
        catalog[1] = (catalog[1][0], "Lake Ferry")
        catalog[3] = (catalog[3][0], "Lake Ferry Repairs")
        args = self.args | dict(catalog=tuple(catalog))
        view = pw.report_focus(**args)
        self.assertEqual((view["prefix"], view["suffix"]), ("", ""))
        focus = wire(view)
        added = wire(pw.append_reports(focus, **args))
        name = "Lake Ferry Repairs"
        self.assertEqual(pw.answer_append(focus, added, (2, name), **args)["label"], name)

    def test_complete_views_have_nothing_to_append_even_when_they_share_a_heading(self):
        _, b, _, d = self.state["grants"]
        pair = self.context(dict(self.state, grants=[b, d]), self.current)
        for args in (pair, self.args | dict(question="Everything?")):
            view = pw.report_focus(**args)
            self.assertFalse(view["more"])
            focus = wire(view)
            self.reject_view(focus, args)
            empty = wire(dict(self.packet, labels=[], focus=sha256(focus).hexdigest()))
            with self.refused():
                pw.answer_append(focus, empty, None, **args)

    def test_invalid_slot_types_and_shapes_fail_before_lookup(self):
        name = DISPLAY[0]
        for selection in (
            False,
            name,
            1,
            [],
            [1, name],
            (name,),
            (1, name, name),
            (True, name),
            ("1", name),
            (1.0, name),
            (0, name),
            (-1, name),
            (33, name),
            (1, None),
            (1, ""),
            (1, "A" * 65),
            (1, "East  Trips"),
        ):
            with self.subTest(selection=selection), self.refused():
                pw.answer_append(self.focus, self.added, selection, **self.args)
        self.resolve.assert_not_called()
        with self.refused():
            pw.answer_append(self.focus, self.added, (5, HIDDEN), **self.args)

    def test_invalid_packet_types_and_sizes_do_not_open_approvals(self):
        for bad in (
            None,
            b"",
            b"x" * 4097,
            bytearray(self.added),
            self.added.decode(),
            self.packet,
        ):
            with self.subTest(kind=type(bad)):
                self.reject_view(bad, self.args)
                with self.refused():
                    pw.answer_append(self.focus, bad, None, **self.args)
        self.resolve.assert_not_called()

    def test_both_exact_packets_are_required_even_for_declines(self):
        for bad in (self.added, self.focus + b" ", self.focus[:-1]):
            self.reject_view(bad, self.args)
        for bad in (
            self.focus,
            self.added + b"\n",
            self.added[:-1],
            wire(pw.report_menu(**self.args)),
            wire(dict(self.packet, focus="0" * 64)),
            wire(dict(self.packet, extra=True)),
            wire(dict(self.packet, labels=self.packet["labels"][::-1])),
            wire(dict(self.packet, labels=[HOST[0]])),
            wire(dict(self.packet, labels=[*self.packet["labels"], HIDDEN])),
        ):
            for choice in ((2, DISPLAY[1]), None):
                with self.subTest(packet=bad, choice=choice), self.refused():
                    pw.answer_append(self.focus, bad, choice, **self.args)

    def test_identical_names_do_not_make_packets_interchangeable_between_requests(self):
        for change in (dict(question="Lake ferry trips?"), dict(request_id="b" * 32)):
            args = self.args | change
            self.reject_view(self.focus, args)
            fresh = wire(pw.report_focus(**args))
            new = pw.append_reports(fresh, **args)
            self.assertEqual(new["labels"], self.packet["labels"])
            self.assertNotEqual(new["focus"], self.packet["focus"])
            with self.refused():
                pw.answer_append(fresh, self.added, None, **args)
            with self.refused():
                pw.answer_append(self.focus, wire(new), None, **self.args)

    def test_changed_unshown_name_invalidates_both_steps(self):
        catalog = list(self.catalog)
        catalog[0] = (catalog[0][0], "River Taxi Schedule")
        self.reject_view(self.focus, self.args | dict(catalog=tuple(catalog)))

    def test_unshown_grant_or_evidence_change_requires_a_fresh_display(self):
        a, *others = self.state["grants"]
        renewed = dict(a, generation=a["generation"] + 1)
        for state, current in (
            (dict(self.state, grants=others), self.current),
            (dict(self.state, grants=[renewed, *others]), self.current),
            (dict(self.state, pin=self.updated.pin), self.updated),
        ):
            args = self.context(state, current)
            self.resolve.reset_mock()
            self.reject_view(self.focus, args)
            fresh = wire(pw.report_focus(**args))
            new = pw.append_reports(fresh, **args)
            selection = (3, new["labels"][0])
            answer = pw.answer_append(fresh, wire(new), selection, **args)
            if len(state["grants"]) == 3:
                self.assertEqual(answer["label"], HOST[2])
                self.assertNotIn(call(a["correction"]), self.resolve.call_args_list)
            elif current is self.updated:
                self.assertEqual(
                    answer, dict(label=HOST[0], status="conflict", support=1, opposition=1)
                )
            else:
                self.assertEqual(answer["label"], HOST[0])

    def test_live_permission_change_during_append_or_final_release(self):
        a, *others = self.state["grants"]
        new = dict(self.state, grants=[dict(a, generation=a["generation"] + 1), *others])
        for step in (2, 3, 4, 6):
            for selection in (None, (1, DISPLAY[0]), (4, DISPLAY[3])):
                latest = Mock(side_effect=chain(repeat(self.state, step - 1), repeat(new)))
                args = self.args | dict(latest=latest)
                with self.subTest(step=step, selection=selection), self.refused():
                    pw.answer_append(self.focus, self.added, selection, **args)
                self.assertGreaterEqual(latest.call_count, step)
        latest = Mock(side_effect=[self.state, self.state, new])
        with self.refused():
            pw.append_reports(self.focus, **(self.args | dict(latest=latest)))
