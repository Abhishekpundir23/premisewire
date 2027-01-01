"""Only the exact sections chosen by the host may enter a correction group."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

import premisewire as pw
from examples.correction_answer_demo import encode
from examples.correction_group_demo import approve, grant


class CorrectionPanelTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        goals = ("east.pass", "west.pass", "north.pass", "south.pass")
        policy = pw.Policy("exports", dict(qa=goals, audit=goals), ())
        self.source = pw.Replica(root / "source.db", policy)
        queue = pw.CorrectionQueue.create(root / "review.db")
        edits = [approve(self.source, queue, goal, i) for i, goal in enumerate(goals)]
        self.rows = [grant(edit, generation=i + 5) for i, edit in enumerate(edits)]
        self.ids = tuple(row["correction"] for row in self.rows)
        self.sections = (self.ids[:1], self.ids[1:3], self.ids[3:])
        self.readers = {
            digest: self.enterContext(pw.prepare_correction(**edit))
            for digest, edit in zip(self.ids, edits, strict=True)
        }
        self.resolve = Mock(side_effect=self.readers.__getitem__)
        self.opening = self.source.journal("desk")
        self.store = pw.JournalStore(root / "desk.db", policy, "desk")
        self.store.apply(self.opening.update(), target=self.opening.pin)
        self.source.record("audit", "assert", "!east.pass", "East needs another review.")
        self.tip = self.source.journal("desk")

    def choice(self, *indices):
        return dict(
            scope="correction-group",
            receiver="desk",
            pin=self.tip.pin,
            grants=[self.rows[i].copy() for i in indices],
        )

    def denied(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current correction panel unavailable\.$")

    def read(self, latest):
        return pw.correction_panel(self.sections, self.tip, latest=latest, resolve=self.resolve)

    def refresh(self, latest, fetch):
        return pw.refresh_correction_panel(
            self.sections, self.store, latest=latest, resolve=self.resolve, fetch=fetch
        )

    def test_all_nonempty_section_subsets_match_strict_groups_without_hidden_metadata(self):
        for indices in ((0,), (1, 2), (3,), (0, 1, 2), (0, 3), (1, 2, 3), (0, 1, 2, 3)):
            with self.subTest(indices=indices):
                state = self.choice(*indices)
                readers = tuple(self.readers[self.ids[i]] for i in indices)
                expected = pw.correction_group(readers, self.tip, latest=state.copy)
                latest = Mock(return_value=state)
                self.resolve.reset_mock()
                packet = encode(self.read(latest))
                self.assertEqual(packet, encode(expected))
                for i, row in enumerate(self.rows):
                    if i not in indices:
                        for key in ("goal", "after", "correction"):
                            self.assertNotIn(row[key].encode(), packet)
                calls = [call(self.ids[i]) for i in indices]
                self.assertEqual(self.resolve.call_args_list, calls)
                self.assertEqual(latest.call_count, 3)
                verified = pw.verify_correction_panel(
                    packet, self.sections, self.tip, latest=latest, resolve=self.resolve
                )
                self.assertEqual(verified, expected)
                self.assertEqual(self.resolve.call_args_list, calls * 2)
                self.assertEqual(latest.call_count, 6)

    def test_layout_counts_every_digest_even_if_its_section_is_omitted(self):
        first = self.ids[:1]
        rest = tuple(f"{i:064x}" for i in range(32))
        latest = self.choice(0).copy
        for bad in (
            (),
            list(self.sections),
            (first, []),
            (first, ()),
            (first, list(rest)),
            (first, ("A" * 64,)),
            (first, (self.ids[2][1:],)),
            (first, (self.ids[3].encode(),)),
            (first, (self.ids[0],)),
            (first, (self.ids[2],) * 2),
            (first, rest),
        ):
            with self.subTest(layout=bad), self.denied():
                pw.correction_panel(bad, self.tip, latest=latest, resolve=self.resolve)
        self.resolve.assert_not_called()
        result = pw.correction_panel(
            (first, rest[:-1]), self.tip, latest=latest, resolve=self.resolve
        )
        self.assertEqual([row["correction"] for row in result["answers"]], list(first))
        self.resolve.assert_called_once_with(first[0])

    def test_reject_partial_duplicate_unknown_or_reordered_sections_before_lookup(self):
        invalid = [self.choice(*s) for s in ((), (1,), (0, 2), (1, 3), (2, 1), (3, 0), (0, 0))]
        unknown = self.choice(0, 3)
        unknown["grants"][1]["correction"] = "0" * 64
        for state in [None, unknown, *invalid]:
            with self.subTest(state=state), self.denied():
                self.read(Mock(return_value=state))
        with self.denied():
            self.read(dict(self.choice(0, 3), pin=self.opening.pin).copy)
        self.resolve.assert_not_called()

    def test_malformed_later_grant_prevents_any_lookup_or_fetch(self):
        state = self.choice(0, 3)
        first, last = state["grants"]
        invalid = [
            dict(state, extra=True),
            dict(state, receiver="other"),
            dict(state, pin="unknown"),
            dict(state, scope="correction-answer"),
            dict(state, grants=(first, last)),
            dict(state, grants=[first, None]),
        ]
        for delta in (
            dict(correction="A" * 64),
            dict(extra=1),
            dict(after="bad"),
            dict(goal=None),
            dict(goal="!south.pass"),
            dict(goal="s" * 65),
            dict(generation=True),
            dict(generation=0),
            dict(generation=2**31),
            dict(generation=1.0),
        ):
            invalid.append(dict(state, grants=[first, dict(last, **delta)]))
        fetch = Mock()
        for i, bad in enumerate(invalid):
            with self.subTest(case=i), self.denied():
                self.refresh(bad.copy, fetch)
        self.resolve.assert_not_called()
        fetch.assert_not_called()

    def test_lookup_failure_or_wrong_reader_never_falls_back_to_the_first_section(self):
        state = self.choice(0, 3)
        for missing in (None, self.readers[self.ids[1]], OSError("private review path")):
            resolve = Mock(side_effect=[self.readers[self.ids[0]], missing])
            with self.denied():
                pw.correction_panel(self.sections, self.tip, latest=state.copy, resolve=resolve)
            self.assertEqual(resolve.call_args_list, [call(self.ids[0]), call(self.ids[3])])
        for key in ("goal", "after"):
            mismatched = self.choice(0, 3)
            mismatched["grants"][1][key] = self.rows[1][key]
            with self.subTest(field=key), self.denied():
                self.read(mismatched.copy)
        self.assertEqual(len(self.read(state.copy)["answers"]), 2)

    def test_resolver_cannot_change_the_opening_decision_in_place(self):
        state = self.choice(0, 3)
        latest = Mock(return_value=state)
        fetch = Mock(return_value=self.tip.update(self.opening.pin))

        def resolve(digest):
            if digest == self.ids[3]:
                state["grants"][0]["generation"] += 1
            return self.readers[digest]

        self.resolve.side_effect = resolve
        with self.denied():
            self.refresh(latest, fetch)
        self.assertEqual(latest.call_count, 2)
        fetch.assert_not_called()
        self.assertEqual(self.store.read().pin, self.opening.pin)

    def test_one_delivery_for_separated_sections_then_no_delivery_on_repeat(self):
        state = self.choice(0, 3)
        latest = Mock(return_value=state)
        fetch = Mock(return_value=self.tip.update(self.opening.pin))
        group = self.refresh(latest, fetch)
        self.assertEqual(latest.call_count, 4)
        self.assertEqual(self.resolve.call_args_list, [call(self.ids[0]), call(self.ids[3])])
        self.assertEqual([r["status"] for r in group["answers"]], ["conflict", "supported"])
        self.assertEqual(self.refresh(latest, fetch), group)
        self.assertEqual(latest.call_count, 7)
        fetch.assert_called_once_with(self.opening.pin, self.tip.pin)
        self.assertEqual(self.store.read().pin, self.tip.pin)

    def test_changed_selection_or_publication_during_fetch_cancels_save(self):
        state = self.choice(0, 3)
        self.source.record("audit", "assert", "south.pass", "South was confirmed.")
        advanced = dict(state, pin=self.source.journal("desk").pin)
        for changed in (None, self.choice(3), self.choice(0, 1, 2, 3), advanced):
            latest = Mock(side_effect=[state, state, changed])
            fetch = Mock(return_value=self.tip.update(self.opening.pin))
            with self.subTest(changed=changed), self.denied():
                self.refresh(latest, fetch)
            fetch.assert_called_once_with(self.opening.pin, self.tip.pin)
            self.assertEqual(self.store.read().pin, self.opening.pin)

    def test_final_denial_after_save_requires_fresh_selection_without_refetch(self):
        state = self.choice(0, 3)
        smaller = self.choice(3)
        latest = Mock(side_effect=[state, state, state, smaller])
        fetch = Mock(return_value=self.tip.update(self.opening.pin))
        with self.denied():
            self.refresh(latest, fetch)
        self.assertEqual(self.store.read().pin, self.tip.pin)
        result = self.refresh(smaller.copy, fetch)
        self.assertEqual(result, self.read(smaller.copy))
        self.assertEqual(len(result["answers"]), 1)
        fetch.assert_called_once_with(self.opening.pin, self.tip.pin)

    def test_packet_cannot_choose_the_sections_or_survive_renewal(self):
        original = self.choice(0, 3)
        packet = encode(self.read(original.copy))
        # A recipient grouping all four corrections together must reject this
        # otherwise valid packet even if its grant matches the sender's exactly.
        self.resolve.reset_mock()
        with self.denied():
            pw.verify_correction_panel(
                packet, (self.ids,), self.tip, latest=original.copy, resolve=self.resolve
            )
        self.resolve.assert_not_called()
        renewed = self.choice(0, 3)
        renewed["grants"][0]["generation"] += 1
        for state in (self.choice(3), self.choice(0, 1, 2, 3), renewed):
            self.resolve.reset_mock()
            with self.denied():
                pw.verify_correction_panel(
                    packet, self.sections, self.tip, latest=state.copy, resolve=self.resolve
                )
            allowed = [call(g["correction"]) for g in state["grants"]]
            self.assertTrue(all(c in allowed for c in self.resolve.call_args_list))
        with self.denied():
            pw.verify_correction_panel(
                packet + b"\n", self.sections, self.tip, latest=original.copy, resolve=self.resolve
            )

    def test_final_change_withholds_previously_valid_bytes(self):
        state = self.choice(0, 3)
        packet = encode(self.read(state.copy))
        latest = Mock(side_effect=[state, state, self.choice(0)])
        with self.denied():
            pw.verify_correction_panel(
                packet, self.sections, self.tip, latest=latest, resolve=self.resolve
            )
        self.assertEqual(latest.call_count, 3)
        self.assertEqual(encode(self.read(state.copy)), packet)
