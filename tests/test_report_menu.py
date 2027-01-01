"""Bind a confirmed export name to one question and a freshly verified panel."""

import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_answer_demo import encode
from examples.correction_group_demo import approve, grant
from premisewire.protocol import decode


class ReportMenuTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        goals = ("west.pass", "east.pass", "north.pass")
        policy = pw.Policy("exports", dict(qa=goals, audit=goals), ())
        self.source = pw.Replica(root / "source.db", policy)
        queue = pw.CorrectionQueue.create(root / "review.db")
        edits = [approve(self.source, queue, goal, i) for i, goal in enumerate(goals)]
        rows = [grant(e, generation=10 + i) for i, e in enumerate(edits)]
        labels = ("West 2", "East 3", "North 7")
        self.keys = tuple(row["correction"] for row in rows)
        self.catalog = tuple(zip(self.keys, labels, strict=True))
        # No reader or display grant for the middle catalog entry.
        self.readers = {
            self.keys[i]: self.enterContext(pw.prepare_correction(**edits[i])) for i in (0, 2)
        }
        self.resolve = Mock(side_effect=self.readers.__getitem__)
        self.current = self.source.journal("desk")
        self.state = dict(
            scope="correction-group",
            receiver="desk",
            pin=self.current.pin,
            grants=[rows[0], rows[2]],
        )
        self.question = "क्या रिपोर्ट तैयार है? 📦"
        self.request_id = "4a" * 16
        self.panel = self.packet()

    def packet(self):
        return encode(
            pw.correction_group(tuple(self.readers.values()), self.current, latest=self.state.copy)
        )

    @property
    def context(self):
        return dict(
            question=self.question,
            request_id=self.request_id,
            panel=self.panel,
            current=self.current,
            catalog=self.catalog,
            latest=self.state.copy,
            resolve=self.resolve,
        )

    def offer(self, **changes):
        return pw.report_menu(**(self.context | changes))

    def answer(self, menu, selection, **changes):
        return pw.answer_report(menu, selection, **(self.context | changes))

    def denied(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current report unavailable\.$")

    def test_exact_ticket_covers_the_turn_and_exposes_only_visible_names(self):
        names = ["West 2", "North 7"]
        context = dict(
            format="premisewire/report-context/1",
            question=self.question,
            request=self.request_id,
            panel=sha256(self.panel).hexdigest(),
            labels=names,
        )
        expected = dict(
            format="premisewire/report-menu/1",
            labels=names,
            ticket=sha256(encode(context)).hexdigest(),
        )
        self.assertEqual(self.offer(), expected)
        self.assertEqual(self.resolve.call_args_list, [call(self.keys[0]), call(self.keys[2])])
        # Omitting a withheld catalog entry has no effect on the ticket.
        reduced = (self.catalog[0], self.catalog[2])
        self.assertEqual(self.offer(catalog=reduced), expected)

    def test_exact_confirmation_and_decline_are_both_checked(self):
        menu = encode(self.offer())
        for name in ("West 2", "North 7", None):
            with self.subTest(name=name):
                self.resolve.reset_mock()
                actual = self.answer(menu, name)
                expected = (
                    None
                    if name is None
                    else dict(label=name, status="supported", support=1, opposition=0)
                )
                self.assertEqual(actual, expected)
                self.assertEqual(
                    self.resolve.call_args_list, [call(self.keys[0]), call(self.keys[2])]
                )
        other = ("East 3", "west 2", "West", "West 2 ", "1", "", self.keys[0])
        for choice in (*other, 0, True, ["West 2"]):
            with self.subTest(choice=choice), self.denied():
                self.answer(menu, choice)

    def test_new_publication_requires_a_new_menu_even_for_an_unchanged_label(self):
        old = encode(self.offer())
        prior = self.panel
        self.source.record("audit", "assert", "!north.pass", "Private reason.")
        self.current = self.source.journal("desk")
        self.state["pin"] = self.current.pin
        self.panel = self.packet()
        with self.denied():
            self.offer(panel=prior)
        with self.denied():
            self.answer(old, "West 2")
        fresh = encode(self.offer())
        self.assertNotEqual(fresh, old)
        self.assertEqual(
            self.answer(fresh, "West 2"),
            dict(label="West 2", status="supported", support=1, opposition=0),
        )
        self.assertEqual(
            self.answer(fresh, "North 7"),
            dict(label="North 7", status="conflict", support=1, opposition=1),
        )

    def test_different_turn_question_or_neighbor_name_cannot_reuse_a_menu(self):
        old = encode(self.offer())
        renamed = self.catalog[:2] + ((self.keys[2], "North 8"),)
        for change in (
            dict(request_id="b" * 32),
            dict(question=self.question + " "),
            dict(catalog=renamed),
        ):
            with self.subTest(change=change):
                self.assertNotEqual(encode(self.offer(**change)), old)
                for confirm in ("West 2", None):
                    with self.denied():
                        self.answer(old, confirm, **change)

    def test_renewing_or_withdrawing_a_neighbor_invalidates_a_visible_choice(self):
        old = encode(self.offer())
        self.state["grants"][1]["generation"] += 1
        with self.denied():
            self.offer()
        self.panel = self.packet()
        with self.denied():
            self.answer(old, "West 2")
        renewed = encode(self.offer())
        self.state["grants"].pop()
        self.panel = encode(
            pw.correction_group((self.readers[self.keys[0]],), self.current, latest=self.state.copy)
        )
        with self.denied():
            self.answer(renewed, "West 2")
        self.assertEqual(self.offer()["labels"], ["West 2"])

    def test_changed_or_unavailable_authority_at_the_last_check_withholds_the_answer(self):
        menu = encode(self.offer())
        for selection in ("West 2", None):
            latest = Mock(side_effect=[self.state, self.state, None])
            with self.subTest(selection=selection), self.denied():
                self.answer(menu, selection, latest=latest)
            self.assertEqual(latest.call_count, 3)
        with self.denied():
            self.answer(menu, "West 2", resolve=Mock(side_effect=OSError("private path")))
        self.assertIsNone(self.answer(menu, None))

    def test_only_exact_menu_bytes_can_confirm_or_decline(self):
        menu = self.offer()
        packet = encode(menu)
        for bad in (
            packet + b"\n",
            packet[:-1],
            b"",
            b"x" * 4097,
            bytearray(packet),
            menu,
            packet.decode(),
            encode(dict(menu, ticket="0" * 64)),
            encode(dict(menu, labels=menu["labels"][::-1])),
            encode(dict(menu, extra=True)),
        ):
            for selection in ("West 2", None):
                with self.subTest(packet_type=type(bad), selection=selection), self.denied():
                    self.answer(bad, selection)

    def test_counts_on_unselected_rows_must_match_current_evidence(self):
        menu = encode(self.offer())
        panel = decode(self.panel)
        panel["answers"][1]["support"] += 1
        for bad in (encode(panel), self.panel + b"\n", b"", bytearray(self.panel)):
            with self.denied():
                self.offer(panel=bad)
            with self.denied():
                self.answer(menu, "West 2", panel=bad)

    def test_questions_count_utf8_bytes_and_preserve_scalar_spelling(self):
        for text in ("?", "a" * 512, "📦" * 128, "e\u0301"):
            self.assertEqual(self.offer(question=text)["labels"], ["West 2", "North 7"])
        decomposed = encode(self.offer(question="e\u0301"))
        with self.denied():
            self.answer(decomposed, "North 7", question="é")
        controls = ("q\x00", "q\n", "q\x1f", "q\x7f", "q\x80", "q\x9f")
        oversized = ("a" * 513, "📦" * 128 + "a")
        for text in ("", "   ", None, False, b"q", "a\ud800", *controls, *oversized):
            with self.subTest(question=repr(text)), self.denied():
                self.offer(question=text)

    def test_request_identifier_is_an_exact_lowercase_hex_string(self):
        for token in (
            "a" * 31,
            "b" * 33,
            "A" * 32,
            "z" * 32,
            self.request_id + "\n",
            self.request_id.encode(),
            0,
            None,
        ):
            with self.subTest(token=token), self.denied():
                self.offer(request_id=token)

    def test_malformed_or_ambiguous_catalog_fails_before_any_lookup(self):
        a, b, c = self.catalog
        for catalog in (
            (),
            list(self.catalog),
            (a, list(b), c),
            (a, (b[0],), c),
            (a, b + (1,), c),
            (a, (a[0], "Another"), c),
            (a, ("F" * 64, b[1]), c),
            (a, ("0" * 63, b[1]), c),
            (a, (b[0].encode(), b[1]), c),
        ):
            with self.subTest(catalog=catalog), self.denied():
                self.offer(catalog=catalog)
        spacing = ("", " ", "East  3", " East", "East ", "East\n", "East\t3")
        invalid = ("East-3", "East_3", "Éast", "١", "X" * 65, b"name", True)
        for label in ("west 2", "NORTH 7", *spacing, *invalid):
            with self.subTest(label=label), self.denied():
                self.offer(catalog=(a, (b[0], label), c))
        self.resolve.assert_not_called()

    def test_catalog_limit_includes_hidden_entries(self):
        extra = tuple((f"{n:064x}", f"Daily {n}") for n in range(30))
        with self.denied():
            self.offer(catalog=self.catalog + extra)
        self.resolve.assert_not_called()
        catalog = ((self.keys[0], "W" * 64), *self.catalog[1:], *extra[:-1])
        self.assertEqual(self.offer(catalog=catalog)["labels"], ["W" * 64, "North 7"])
