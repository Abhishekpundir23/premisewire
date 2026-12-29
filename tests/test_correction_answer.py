"""Check a current answer against a real, previously approved correction."""

import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from experiments.correction_edits.cases import Case
from experiments.correction_edits.replay import record, wire


class CorrectionAnswerTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        case = Case(
            "review",
            "East export",
            "West export",
            passed=False,
            agrees=False,
            withdraw=False,
            reverse=False,
        )
        saved = record(case, root)
        policy = pw.Policy(**saved["policy"])
        self.writer = pw.Replica(root / "writer.db", policy)
        self.before = pw.Journal(policy, "desk").apply(
            bytes.fromhex(saved["initial"]), target=saved["opening"]
        )
        self.after = self.before.apply(bytes.fromhex(saved["delta"]), target=saved["closing"])
        self.grant = dict(
            scope="correction-answer",
            receiver="desk",
            goal="item.pass",
            after=self.after.pin,
            pin=self.after.pin,
            generation=7,
        )
        self.options = dict(
            data=saved["packet"].encode(),
            before=self.before,
            after=self.after,
            current=self.after,
            edit=pw.CorrectionEdit(**saved["edit"]),
            review_id=saved["queue"],
            generation=1,
            latest=self.grant.copy,
        )
        self.expected = dict(
            format="premisewire/correction-answer/1",
            correction=sha256(self.options["data"]).hexdigest(),
            receiver="desk",
            goal="item.pass",
            after=self.after.pin,
            pin=self.after.pin,
            generation=7,
            at_edit="supported",
            status="supported",
            support=1,
            opposition=0,
        )

    def denied(self, operation, *args, **changes):
        with self.assertRaisesRegex(pw.WireError, r"^Current correction answer unavailable\.$"):
            operation(*args, **(self.options | changes))

    def test_exact_answer_and_render_hide_the_review_and_private_evidence(self):
        answer = pw.correction_answer(**self.options)
        self.assertEqual(answer, self.expected)
        self.assertEqual(pw.verify_correction_answer(wire(answer), **self.options), self.expected)
        self.assertEqual(
            pw.render_correction_answer(**self.options),
            "Current item.pass    supported\nActive reports    1 for, 0 against",
        )
        self.assertLessEqual(len(wire(answer)), 1024)

    def test_count_each_active_report_and_preserve_disagreement(self):
        for writer, kind, value, support, opposition, status in (
            ("audit", "assert", "!item.pass", 1, 1, "conflict"),
            ("audit", "assert", "!item.pass", 1, 2, "conflict"),
            ("audit", "retract", "audit:2", 1, 1, "conflict"),
            ("qa", "retract", "qa:4", 0, 1, "refuted"),
            ("audit", "retract", "audit:3", 0, 0, "unknown"),
        ):
            with self.subTest(value=value, status=status):
                self.writer.record(writer, kind, value, "Private evidence.")
                current = self.writer.journal("desk")
                self.grant["pin"] = current.pin
                options = dict(self.options, current=current)
                expected = dict(
                    self.expected,
                    pin=current.pin,
                    status=status,
                    support=support,
                    opposition=opposition,
                )
                self.assertEqual(pw.correction_answer(**options), expected)
                self.assertEqual(
                    pw.render_correction_answer(**options),
                    f"Current item.pass    {status}\nActive reports    {support} for, "
                    f"{opposition} against\nAt correction    supported",
                )

    def test_lost_update_and_late_delivery_cannot_restore_an_old_answer(self):
        self.writer.record("audit", "assert", "!item.pass", "Independent failure.")
        lost = self.writer.journal("desk")
        self.writer.record("qa", "assert", "nearby.pass", "A different job.")
        fresh = self.writer.journal("desk")
        self.grant["pin"] = fresh.pin
        for stale in (self.after, lost):
            self.denied(pw.render_correction_answer, current=stale)
        caught_up = self.after.apply(fresh.update(self.after.pin), target=fresh.pin)
        current = dict(self.options, current=caught_up)
        self.assertEqual(pw.correction_answer(**current)["status"], "conflict")
        self.denied(pw.verify_correction_answer, wire(self.expected), current=caught_up)

    def test_matching_verdict_does_not_make_a_cached_packet_current(self):
        self.writer.record("qa", "assert", "!nearby.pass", "Unrelated failure.")
        now = self.writer.journal("desk")
        self.grant["pin"] = now.pin
        self.assertEqual(
            pw.correction_answer(**dict(self.options, current=now)),
            dict(self.expected, pin=now.pin),
        )
        self.denied(pw.verify_correction_answer, wire(self.expected), current=now)

    def test_current_history_must_include_the_exact_commit(self):
        split = self.before.boundaries + [
            dict(kind="commit", events=[event.id]) for event in self.after.events[-2:]
        ]
        other = pw.Journal(self.writer.policy, "desk", self.after.events, boundaries=split)
        self.assertEqual(other.snapshot, self.after.snapshot)
        self.assertNotEqual(other.pin, self.after.pin)
        for current in (self.before, other):
            self.grant["pin"] = current.pin
            self.denied(pw.correction_answer, current=current)

    def test_recheck_the_original_approval_independently_of_display_permission(self):
        for change in (
            dict(before=self.after),
            dict(after=self.before),
            dict(edit=replace(self.options["edit"], evidence="A different report.")),
            dict(review_id="0" * 32),
            dict(generation=7),
            dict(data=self.options["data"] + b" "),
        ):
            self.denied(pw.render_correction_answer, **change)

    def test_grant_must_cover_the_exact_answer(self):
        for bad in (
            None,
            {},
            dict(scope="correction-write"),
            dict(receiver="elsewhere"),
            dict(goal="nearby.pass"),
            dict(after=self.before.pin),
            dict(pin=self.before.pin),
            dict(extra=True),
            dict(generation=True),
            dict(generation=0),
            dict(generation=2**31),
        ):
            grant = self.grant | bad if bad else bad
            with self.subTest(grant=grant):
                self.denied(pw.correction_answer, latest=Mock(return_value=grant))

        async def delayed():
            return self.grant.copy()

        self.denied(pw.render_correction_answer, latest=delayed)

    def test_permissions_are_sampled_again_before_release(self):
        for operation, args in (
            (pw.correction_answer, ()),
            (pw.render_correction_answer, ()),
            (pw.verify_correction_answer, (wire(self.expected),)),
        ):
            for final in (
                None,
                dict(self.grant, generation=8),
                dict(self.grant, pin=self.before.pin),
                RuntimeError("Private error."),
            ):
                latest = Mock(side_effect=[self.grant.copy(), final])
                self.denied(operation, *args, latest=latest)
                self.assertEqual(latest.call_count, 2)

    def test_renewal_at_the_same_pin_requires_a_fresh_answer(self):
        self.grant["generation"] = 8
        self.denied(pw.verify_correction_answer, wire(self.expected))
        renewed = dict(self.expected, generation=8)
        self.assertEqual(pw.verify_correction_answer(wire(renewed), **self.options), renewed)

    def test_packet_requires_exact_canonical_bytes(self):
        data = wire(self.expected)
        for invalid in (
            self.expected,
            bytearray(data),
            b"",
            b"x" * 1025,
            data + b"\n",
            wire(dict(self.expected, correction="0" * 64)),
            wire(dict(self.expected, support=True)),
            wire(dict(self.expected, status="unknown")),
            wire(dict(self.expected, evidence="Private evidence.")),
        ):
            self.denied(pw.verify_correction_answer, invalid)

    def prepare_refresh(self, start=None):
        saved = start or self.after
        self.store = pw.JournalStore(
            self.writer.path.parent / "reader.db", self.writer.policy, "desk"
        )
        self.store.apply(saved.update(), target=saved.pin)
        self.writer.record("audit", "assert", "!item.pass", "Independent failure.")
        self.tip = self.writer.journal("desk")
        self.grant["pin"] = self.tip.pin
        self.frame = self.tip.update(saved.pin)
        self.fetch = Mock(return_value=self.frame)
        self.options.pop("current")
        self.options.update(store=self.store, fetch=self.fetch)

    def reopen(self):
        return pw.JournalStore(self.store.path, self.writer.policy, "desk")

    def test_refresh_fetches_one_suffix_then_replays_identical_bytes_after_restart(self):
        self.prepare_refresh()
        expected = wire(dict(self.expected, pin=self.tip.pin, status="conflict", opposition=1))
        self.assertEqual(wire(pw.refresh_correction_answer(**self.options)), expected)
        self.options["store"] = self.reopen()
        self.assertEqual(wire(pw.refresh_correction_answer(**self.options)), expected)
        self.fetch.assert_called_once_with(self.after.pin, self.tip.pin)

    def test_refresh_requires_the_approved_commit_before_fetching(self):
        self.prepare_refresh(start=self.before)
        self.denied(pw.refresh_correction_answer)
        self.fetch.assert_not_called()
        self.assertEqual(self.store.read().pin, self.before.pin)

    def test_failed_or_crossed_fetch_preserves_the_stored_history(self):
        self.prepare_refresh()
        self.writer.record("qa", "assert", "nearby.pass", "Different publication.")
        later = self.writer.journal("desk")
        for bad in (
            OSError("Private path."),
            None,
            self.frame[:-1],
            bytearray(self.frame),
            later.update(self.after.pin),
            self.tip.update(self.before.pin),
        ):
            fetch = Mock(side_effect=[bad])
            self.denied(pw.refresh_correction_answer, fetch=fetch)
            fetch.assert_called_once_with(self.after.pin, self.tip.pin)
            self.assertEqual(self.store.read().pin, self.after.pin)

    def test_revoked_or_renewed_grant_during_fetch_prevents_storage(self):
        self.prepare_refresh()
        for changed in (None, dict(self.grant, generation=8), dict(self.grant, pin=self.after.pin)):
            self.fetch.reset_mock()
            latest = Mock(side_effect=[self.grant.copy(), changed])
            self.denied(pw.refresh_correction_answer, latest=latest)
            self.fetch.assert_called_once_with(self.after.pin, self.tip.pin)
            self.assertEqual(self.store.read().pin, self.after.pin)

    def test_revocation_after_storage_withholds_the_answer(self):
        self.prepare_refresh()

        def latest():
            return self.grant.copy() if self.store.read().pin == self.after.pin else None

        self.denied(pw.refresh_correction_answer, latest=latest)
        self.assertEqual(self.reopen().read().pin, self.tip.pin)
        self.assertEqual(pw.refresh_correction_answer(**self.options)["status"], "conflict")
        self.fetch.assert_called_once_with(self.after.pin, self.tip.pin)

    def test_matching_concurrent_delivery_does_not_repeat_the_commit(self):
        self.prepare_refresh()

        def deliver(saved, target):
            self.reopen().apply(self.tip.update(saved), target=target)
            return self.frame

        self.fetch.side_effect = deliver
        self.assertEqual(pw.refresh_correction_answer(**self.options)["pin"], self.tip.pin)
        self.assertEqual(self.store.read().boundaries, self.tip.boundaries)

    def test_competing_delivery_cannot_hide_a_reply_to_a_different_request(self):
        self.prepare_refresh()

        def crossed(saved, target):
            self.reopen().apply(self.frame, target=target)
            return self.tip.update(self.before.pin)

        self.fetch.side_effect = crossed
        self.denied(pw.refresh_correction_answer)
        self.assertEqual(self.reopen().read().pin, self.tip.pin)

    def test_read_only_store_cannot_request_a_suffix_it_cannot_save(self):
        self.prepare_refresh()
        store = pw.JournalStore(self.store.path, self.writer.policy, "desk", read_only=True)
        self.denied(pw.refresh_correction_answer, store=store)
        self.fetch.assert_not_called()
        self.store.apply(self.frame, target=self.tip.pin)
        self.assertEqual(
            pw.refresh_correction_answer(**(self.options | dict(store=store)))["status"], "conflict"
        )
        self.fetch.assert_not_called()

    def test_late_fetch_cannot_overwrite_a_newer_publication(self):
        self.prepare_refresh()
        self.writer.record("audit", "retract", "audit:2", "Independent result withdrawn.")
        newer = self.writer.journal("desk")

        def deliver(saved, target):
            self.reopen().apply(newer.update(saved), target=newer.pin)
            return self.frame

        self.fetch.side_effect = deliver
        self.denied(pw.refresh_correction_answer)
        self.assertEqual(self.store.read().pin, newer.pin)
