"""Short questions must preserve the exact name and the host's current decision."""

import unittest
from contextlib import ExitStack
from itertools import chain, combinations, repeat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_group_demo import approve
from examples.report_menu_demo import Desk, wire
from premisewire.protocol import decode
from premisewire.report_focus import _focus


def view(question, labels):
    return _focus(question, dict(labels=labels, ticket="f" * 64))


def names(focus):
    return [" ".join((focus["prefix"], row, focus["suffix"])).strip() for row in focus["rows"]]


class FocusLayoutTests(unittest.TestCase):
    labels = [
        "North Spring Orders",
        "South Winter Stock",
        "North Summer Orders",
        "South Spring Returns",
        "West Winter Orders",
        "East Winter Docks",
    ]

    def test_narrowest_shared_term_then_question_order_with_host_order_preserved(self):
        north = [self.labels[0], self.labels[2]]
        spring = [self.labels[0], self.labels[3]]
        self.assertEqual(names(view("Orders North", self.labels)), north)
        self.assertEqual(names(view("Spring NORTH", self.labels)), spring)
        self.assertEqual(names(view("📦 ¿nOrTh? Spring", self.labels)), north)

    def test_no_term_may_exclude_a_leader_or_gather_more_than_four(self):
        for q in ("Spring Winter WINTER", "SPRING Summer", "Docks", "🛶", "Northern"):
            with self.subTest(question=q):
                self.assertEqual(names(view(q, self.labels)), self.labels)
        labels = ["Depot " + name for name in self.labels[:5]] + self.labels[5:]
        self.assertEqual(names(view("Depot", labels)), labels)
        labels[4] = self.labels[4]
        self.assertEqual(names(view("Depot", labels)), labels[:4])

    def test_heading_and_show_all_costs_must_be_strictly_recovered(self):
        labels = ["Hot Tea", "Hot Cocoa"]
        for tail in ([], ["Cake Loaf"], ["Cake Loaf Box"]):
            focus = view("Hot", labels + tail)
            self.assertEqual(focus["rows"], labels + tail)
            self.assertFalse(focus["more"])
            self.assertEqual(focus["prefix"], "")
        shorter = view("Hot", [*labels, "Cake Loaf Box Count"])
        self.assertEqual(shorter["rows"], ["Tea", "Cocoa"])
        self.assertTrue(shorter["more"])
        self.assertEqual(shorter["prefix"], "Hot")

    def test_excluded_names_break_fragment_ties_even_with_different_case(self):
        labels = ["East Morning Boxes", "East Night Boxes", "West MORNING Dispatch Log"]
        # Morning alone is ambiguous. Both one-word edges work, so prefer the prefix.
        left = view("East", labels)
        self.assertEqual((left["prefix"], left["suffix"]), ("East", ""))
        self.assertEqual(left["rows"], ["Morning Boxes", "Night Boxes"])
        labels[2] = "West MORNING boxes Sent"
        right = view("East", labels)
        self.assertEqual((right["prefix"], right["suffix"]), ("", "Boxes"))
        self.assertEqual(right["rows"], ["East Morning", "East Night"])
        labels[2] = "West Mornings Boxes Sent"
        self.assertEqual(view("East", labels)["rows"], ["Morning", "Night"])

    def test_nested_names_keep_their_full_spelling(self):
        labels = ["Print Queue", "Print Queue Delays", "Filament Usage by Colour"]
        focus = view("Print Queue", labels)
        self.assertEqual(focus["rows"], labels[:2])
        self.assertTrue(focus["more"])
        self.assertEqual((focus["prefix"], focus["suffix"]), ("", ""))

    def test_a_full_catalog_of_long_names_stays_within_the_packet_budget(self):
        labels = [f"{i:064d}" for i in range(32)]
        focus = view("Any report?", labels)
        self.assertEqual(focus["rows"], labels)
        self.assertLessEqual(len(wire(focus)), 4096)

    def test_every_visible_subset_round_trips_at_no_extra_cost(self):
        pool = [*self.labels, "North Spring Orders Returned"]
        for width in range(1, len(pool) + 1):
            for subset in combinations(pool, width):
                labels = list(subset)
                for q in ("North", "Summer Spring", "Orders Winter", "Stock", "Unknown"):
                    focus = view(q, labels)
                    shown = names(focus)
                    self.assertEqual(shown, [name for name in labels if name in shown])
                    self.assertEqual(focus["more"], shown != labels)
                    hits = {s: len(set(q.split()) & set(s.split())) for s in labels}
                    self.assertTrue(
                        all(s in shown for s in labels if hits[s] == max(hits.values()))
                    )
                    display = list(focus["rows"])
                    if focus["prefix"] or focus["suffix"]:
                        display.append(f"{focus['prefix']} … {focus['suffix']}")
                        for row, label in zip(focus["rows"], shown, strict=True):
                            for other in labels:
                                if other != label:
                                    self.assertNotIn(f" {row.lower()} ", f" {other.lower()} ")
                    if focus["more"]:
                        display.append("Show all reports")
                    cost = len(" ".join(display).split())
                    full = len(" ".join(labels).split())
                    if display == labels:
                        self.assertEqual(cost, full)
                    else:
                        self.assertLess(cost, full)


class ReportFocusTests(unittest.TestCase):
    first = "North Pier Rental Fees"
    extra = "South Pier Repair Costs"
    last = "North Pier Late Fees"
    hidden = "Late Records"
    question = "📦 Show the north pier fees?"
    turn = "4a" * 16

    @classmethod
    def setUpClass(cls):
        stack = cls.enterClassContext(ExitStack())
        root = Path(stack.enter_context(TemporaryDirectory()))
        desk = Desk(root, stack, (cls.first, cls.extra, cls.last, cls.hidden))
        cls.catalog = desk.catalog
        cls.layout = desk.layout
        cls.current = desk.source.journal("desk")
        cls.state = desk.latest()
        cls.readers = {key: desk.resolve(key) for key, _ in cls.catalog[:-1]}
        approve(desk.source, desk.queue, desk.goals[1], 4)
        cls.updated = desk.source.journal("desk")

    def context(self, state, current):
        panel = pw.correction_panel(
            self.layout, current, latest=state.copy, resolve=self.readers.__getitem__
        )
        return dict(
            question=self.question,
            request_id=self.turn,
            panel=wire(panel),
            current=current,
            catalog=self.catalog,
            latest=state.copy,
            resolve=self.resolve,
        )

    def setUp(self):
        self.resolve = Mock(side_effect=self.readers.__getitem__)
        self.args = self.context(self.state, self.current)
        self.offer = pw.report_focus(**self.args)
        self.saved = wire(self.offer)

    def tearDown(self):
        self.assertNotIn(call(self.catalog[-1][0]), self.resolve.call_args_list)

    def denied(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current report unavailable\.$")

    def reject(self, saved, args):
        with self.denied():
            pw.expand_report(saved, **args)
        for name in (self.first, None):
            with self.denied():
                pw.answer_focus(saved, name, **args)

    def test_heading_uses_only_authorized_names_and_preserves_the_ticket(self):
        full = pw.report_menu(**self.args)
        self.assertEqual(
            self.offer,
            dict(
                format="premisewire/report-focus/1",
                ticket=full["ticket"],
                prefix="North Pier",
                rows=["Rental", "Late"],
                suffix="Fees",
                more=True,
            ),
        )
        self.assertEqual(pw.expand_report(self.saved, **self.args), full)
        self.assertEqual(full["labels"], [self.first, self.extra, self.last])
        self.assertEqual(self.resolve.call_args_list, [call(k) for k in self.readers] * 3)

    def test_confirmation_needs_the_full_shown_name_and_expansion_unlocks_the_rest(self):
        for label in (self.first, self.last):
            self.assertEqual(
                pw.answer_focus(self.saved, label, **self.args),
                dict(label=label, status="supported", support=1, opposition=0),
            )
        self.assertIsNone(pw.answer_focus(self.saved, None, **self.args))
        for choice in ("Late", self.extra, self.hidden, self.first.lower(), "1", 1, False, []):
            with self.subTest(choice=choice), self.denied():
                pw.answer_focus(self.saved, choice, **self.args)
        full = wire(pw.expand_report(self.saved, **self.args))
        self.assertEqual(pw.answer_report(full, self.extra, **self.args)["label"], self.extra)
        with self.denied():
            pw.answer_report(self.saved, self.first, **self.args)
        self.reject(full, self.args)

    def test_expansion_is_available_even_without_an_omission(self):
        args = self.args | dict(question="📦" * 128)
        focus = pw.report_focus(**args)
        self.assertFalse(focus["more"])
        self.assertEqual(pw.expand_report(wire(focus), **args), pw.report_menu(**args))
        a, _, c = self.state["grants"]
        pair = self.context(dict(self.state, grants=[a, c]), self.current)
        short = pw.report_focus(**pair)
        self.assertFalse(short["more"])
        self.assertEqual(short["rows"], ["Rental", "Late"])
        self.assertEqual(pw.expand_report(wire(short), **pair)["labels"], [self.first, self.last])
        with self.denied():
            pw.report_focus(**(args | dict(question=args["question"] + "a")))

    def test_hidden_entries_count_toward_the_catalog_limit_without_being_opened(self):
        hidden = tuple((f"{i:064x}", f"{i:064d}") for i in range(28))
        args = self.args | dict(catalog=self.catalog + hidden)
        self.assertEqual(pw.report_focus(**args), self.offer)
        self.assertEqual(
            pw.expand_report(self.saved, **args)["labels"], [self.first, self.extra, self.last]
        )
        self.assertEqual(self.resolve.call_args_list, [call(k) for k in self.readers] * 3)
        with self.denied():
            pw.report_focus(**(args | dict(catalog=args["catalog"] + (("f" * 64, "Extra"),))))

    def test_only_the_exact_original_short_view_can_be_expanded_answered_or_declined(self):
        for packet in (
            self.saved + b"\n",
            self.saved[:-1],
            b"",
            b"x" * 4097,
            bytearray(self.saved),
            self.offer,
            self.saved.decode(),
        ):
            self.reject(packet, self.args)
        for change in (
            dict(prefix=""),
            dict(suffix=""),
            dict(rows=["Late", "Rental"]),
            dict(rows=["Rental", "Late", self.extra]),
            dict(more=False),
            dict(more=1),
            dict(ticket="0" * 64),
            dict(extra=True),
        ):
            self.reject(wire(self.offer | change), self.args)

    def test_even_an_unshown_label_or_count_is_bound_to_this_request(self):
        other = list(self.catalog)
        other[1] = (other[1][0], "Updated South Pier Repair Costs")
        for change in (
            dict(catalog=tuple(other)),
            dict(request_id="a" * 32),
            dict(question=self.question + " "),
        ):
            args = self.args | change
            fresh = pw.report_focus(**args)
            self.assertEqual(fresh | dict(ticket=self.offer["ticket"]), self.offer)
            self.reject(self.saved, args)
        panel = decode(self.args["panel"])
        panel["answers"][1]["support"] += 1
        self.reject(self.saved, self.args | dict(panel=wire(panel)))

    def test_withdrawal_renewal_and_new_evidence_each_expire_the_old_question(self):
        a, b, c = self.state["grants"]
        withdrawn = self.context(dict(self.state, grants=[a, c]), self.current)
        renewed = self.context(
            dict(self.state, grants=[a, dict(b, generation=b["generation"] + 1), c]), self.current
        )
        changed = self.context(dict(self.state, pin=self.updated.pin), self.updated)
        for args in (withdrawn, renewed, changed):
            self.resolve.reset_mock()
            self.reject(self.saved, args)
            new = wire(pw.report_focus(**args))
            self.assertEqual(pw.answer_focus(new, self.first, **args)["label"], self.first)
            if args is withdrawn:
                self.assertNotIn(call(b["correction"]), self.resolve.call_args_list)
        full = pw.expand_report(wire(pw.report_focus(**changed)), **changed)
        self.assertEqual(pw.answer_report(wire(full), self.extra, **changed)["support"], 2)

    def test_live_grant_can_change_between_reopening_and_the_final_release(self):
        a, b, c = self.state["grants"]
        renewed = dict(self.state, grants=[a, dict(b, generation=b["generation"] + 1), c])
        for stable in (3, 5):
            for choice in (self.first, None):
                latest = Mock(side_effect=chain(repeat(self.state, stable), repeat(renewed)))
                with self.subTest(stable=stable, choice=choice), self.denied():
                    pw.answer_focus(self.saved, choice, **(self.args | dict(latest=latest)))
                self.assertGreater(latest.call_count, stable)
