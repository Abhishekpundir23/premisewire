"""Compare one prepared approval with fresh verification under each live grant."""

import gc
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import current_thread
from unittest.mock import Mock, patch

import premisewire as pw
from experiments.correction_edits.cases import Case
from experiments.correction_edits.replay import record, wire


class PreparedCorrectionTests(unittest.TestCase):
    def approval(self, *, withdraw=False):
        root = Path(self.enterContext(TemporaryDirectory()))
        case = Case(
            "review",
            "East export",
            "West export",
            passed=False,
            agrees=False,
            withdraw=withdraw,
            reverse=False,
        )
        saved = record(case, root)
        policy = pw.Policy(**saved["policy"])
        writer = pw.Replica(root / "writer.db", policy)
        before = pw.Journal(policy, "desk").apply(
            bytes.fromhex(saved["initial"]), target=saved["opening"]
        )
        after = before.apply(bytes.fromhex(saved["delta"]), target=saved["closing"])
        return writer, dict(
            data=saved["packet"].encode(),
            before=before,
            after=after,
            edit=pw.CorrectionEdit(**saved["edit"]),
            review_id=saved["queue"],
            generation=1,
        )

    def grant(self, after):
        return dict(
            scope="correction-answer",
            receiver="desk",
            goal="item.pass",
            after=after.pin,
            pin=after.pin,
            generation=7,
        )

    def refused(self):
        return self.assertRaisesRegex(pw.WireError, r"^Current correction answer unavailable\.$")

    def test_each_read_matches_fresh_bytes_after_replacement_or_withdrawal(self):
        for withdraw in (False, True):
            writer, original = self.approval(withdraw=withdraw)
            grant = self.grant(original["after"])
            initial = "unknown" if withdraw else "supported"
            disputed = "refuted" if withdraw else "conflict"
            with self.subTest(withdraw=withdraw), pw.prepare_correction(**original) as reader:
                for report, expected in (
                    (None, initial),
                    (("assert", "!item.pass"), disputed),
                    (("retract", "audit:2"), initial),
                ):
                    if report:
                        writer.record("audit", *report, "Independent check.")
                    current = writer.journal("desk")
                    grant["pin"] = current.pin
                    options = dict(current=current, latest=grant.copy)
                    fresh = pw.correction_answer(**original, **options)
                    self.assertEqual((fresh["at_edit"], fresh["status"]), (initial, expected))
                    packet = wire(fresh)
                    self.assertEqual(wire(reader.answer(**options)), packet)
                    self.assertEqual(reader.verify(packet, **options), fresh)
                    self.assertEqual(
                        reader.render(**options), pw.render_correction_answer(**original, **options)
                    )

    def test_preparation_checks_history_once_across_all_operations(self):
        writer, original = self.approval()
        current = original["after"]
        latest = self.grant(current).copy
        store = pw.JournalStore(writer.path.parent / "reader.db", writer.policy, "desk")
        store.apply(current.update(), target=current.pin)
        fetch = Mock()
        with (
            patch(
                "premisewire.correction_answer.verify_correction_change",
                wraps=pw.verify_correction_change,
            ) as check,
            pw.prepare_correction(**original) as reader,
        ):
            check.assert_called_once()
            row = reader.answer(current, latest=latest)
            self.assertEqual(reader.verify(wire(row), current, latest=latest), row)
            self.assertEqual(reader.refresh(store, latest=latest, fetch=fetch), row)
            self.assertIn("supported", reader.render(current, latest=latest))
            fetch.assert_not_called()
            check.assert_called_once()

    def test_open_reader_does_not_keep_journals_requests_or_evidence(self):
        _, original = self.approval()
        current = original["after"]
        private = [
            original["edit"].request.encode(),
            *(e.evidence.encode() for e in current.events),
        ]
        latest = self.grant(current).copy
        with pw.prepare_correction(**original) as reader:
            reader.answer(current, latest=latest)
            # Walk the reader's own state, excluding class metadata and the host thread.
            pending, seen = [reader], set()
            while pending:
                value = pending.pop()
                if id(value) in seen or isinstance(value, type) or value is current_thread():
                    continue
                seen.add(id(value))
                self.assertIsNot(value, latest)
                self.assertNotIsInstance(value, (pw.Journal, pw.CorrectionEdit, pw.Event))
                if isinstance(value, (str, bytes)):
                    raw = value.encode() if isinstance(value, str) else value
                    self.assertFalse(any(fragment in raw for fragment in private))
                pending.extend(gc.get_referents(value))

    def test_results_belong_to_the_caller(self):
        _, original = self.approval()
        current = original["after"]
        latest = self.grant(current).copy
        fresh = pw.correction_answer(**original, current=current, latest=latest)
        with pw.prepare_correction(**original) as reader:
            reader.answer(current, latest=latest).clear()
            reader.verify(wire(fresh), current, latest=latest)["support"] = 100
            self.assertEqual(reader.answer(current, latest=latest), fresh)

    def test_independent_reviews_with_identical_history_cannot_exchange_receipts(self):
        _, first = self.approval()
        _, second = self.approval()
        current = first["after"]
        self.assertEqual(current.pin, second["after"].pin)
        self.assertNotEqual(first["review_id"], second["review_id"])
        latest = self.grant(current).copy
        with pw.prepare_correction(**first) as a, pw.prepare_correction(**second) as b:
            left = a.answer(current, latest=latest)
            right = b.answer(current, latest=latest)
            self.assertNotEqual(left["correction"], right["correction"])
            self.assertEqual(dict(left, correction=right["correction"]), right)
            with self.refused():
                a.verify(wire(right), current, latest=latest)
            with self.refused():
                b.verify(wire(left), current, latest=latest)

    def test_invalid_approval_never_opens_even_while_a_valid_reader_exists(self):
        _, original = self.approval()
        after, edit = original["after"], original["edit"]
        latest = self.grant(after).copy
        with pw.prepare_correction(**original) as valid:
            for delta in (
                dict(data=bytearray(original["data"])),
                dict(data=original["data"] + b" "),
                dict(before=after),
                dict(after=original["before"]),
                dict(review_id="0" * 32),
                dict(generation=7),
                dict(generation=True),
                dict(edit=replace(edit, sequence=True)),
                dict(edit=replace(edit, request="Review a different job.")),
                dict(edit=replace(edit, evidence="Different evidence.")),
                dict(edit=replace(edit, replacement=None)),
            ):
                args = original | delta
                with self.subTest(delta=delta):
                    with self.refused():
                        pw.correction_answer(**args, current=after, latest=latest)
                    with self.refused(), pw.prepare_correction(**args):
                        self.fail("Opened an invalid approval")
            self.assertEqual(valid.answer(after, latest=latest)["status"], "supported")

    def test_trusted_publication_still_needs_the_exact_approved_boundary_and_receiver(self):
        writer, original = self.approval()
        before, after = original["before"], original["after"]
        split = before.boundaries + [
            dict(kind="commit", events=[event.id]) for event in after.events[-2:]
        ]
        other = pw.Journal(writer.policy, "desk", after.events, boundaries=split)
        self.assertEqual(other.snapshot, after.snapshot)
        self.assertNotEqual(other.pin, after.pin)
        with self.refused(), pw.prepare_correction(**dict(original, after=other)):
            self.fail("Accepted the same events in two separate commits")
        with pw.prepare_correction(**original) as reader:
            for current in (before, other, writer.journal("elsewhere")):
                grant = dict(self.grant(after), pin=current.pin, receiver=current.receiver)
                with self.refused():
                    reader.answer(current, latest=grant.copy)

    def test_display_grant_must_match_all_fields_and_survive_a_second_read(self):
        _, original = self.approval()
        current = original["after"]
        grant = self.grant(current)
        with pw.prepare_correction(**original) as reader:
            for delta in (
                dict(scope="correction-write"),
                dict(receiver="elsewhere"),
                dict(goal="nearby.pass"),
                dict(after=original["before"].pin),
                dict(pin=original["before"].pin),
                dict(generation=True),
                dict(extra=True),
            ):
                with self.subTest(delta=delta), self.refused():
                    reader.render(current, latest=(grant | delta).copy)
            packet = wire(reader.answer(current, latest=grant.copy))
            for operation, args in (
                (reader.answer, ()),
                (reader.render, ()),
                (reader.verify, (packet,)),
            ):
                latest = Mock(side_effect=[grant.copy(), None])
                with self.refused():
                    operation(*args, current, latest=latest)
                self.assertEqual(latest.call_count, 2)

    def test_same_counts_and_status_do_not_make_an_older_or_corrupt_packet_current(self):
        writer, original = self.approval()
        after = original["after"]
        with pw.prepare_correction(**original) as reader:
            old = reader.answer(after, latest=self.grant(after).copy)
            writer.record("qa", "assert", "nearby.pass", "Independent job.")
            current = writer.journal("desk")
            latest = dict(self.grant(after), pin=current.pin).copy
            fresh = reader.answer(current, latest=latest)
            self.assertEqual(fresh, dict(old, pin=current.pin))
            for bad in (
                wire(old),
                bytearray(wire(fresh)),
                wire(fresh) + b"\n",
                b"x" * 1025,
                wire(dict(fresh, support=True)),
                wire(dict(fresh, status="refuted")),
            ):
                with self.subTest(packet=bad), self.refused():
                    reader.verify(bad, current, latest=latest)
