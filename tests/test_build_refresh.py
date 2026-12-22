"""A verified historical packet is never enough to display a current archive answer."""

import unittest
from copy import deepcopy
from hashlib import sha256
from unittest.mock import Mock

from examples.build_review_demo import capture
from premisewire import (
    WireError,
    answer_build,
    bookmark_build_answer,
    canonical,
    explain_build,
    pin_build,
    refresh_build_answer,
    render_build_refresh,
    verify_build_refresh,
)
from premisewire.protocol import decode


def raw(obj):
    return canonical(obj).encode()


def digest(obj):
    return sha256(raw(obj)).hexdigest()


class BuildRefreshTest(unittest.TestCase):
    def setUp(self):
        self.a = [capture(), capture(unit="success"), capture("success", "success")]
        self.b = self.a[::2]
        self.context = pin_build(self.a, self.b, left_mode="commits")
        self.report = explain_build(self.a, self.b, expected=self.context)
        self.original = self.report["question"]
        self.explanation = raw(self.report)
        self.active, self.row = self.authorized(1, [11340, 11341])
        reader = Mock(return_value=self.row)
        opts = dict(expected=self.context, grant=self.active["grant"], lookup=reader)
        original = self.explanation, self.a, self.b
        self.previous = raw(answer_build(*original, **opts))
        self.inputs = self.previous, *original
        reader.reset_mock()
        self.saved = bookmark_build_answer(*self.inputs, **opts)
        reader.assert_called_once_with()
        self.authority = Mock(return_value=self.active)
        self.lookup = Mock(return_value=self.row)
        self.options = dict(
            expected=self.context, bookmark=self.saved, authority=self.authority, lookup=self.lookup
        )

    def authorized(self, revision, positions):
        scope = dict(archive="sensitive-source", revision=revision, explanation=digest(self.report))
        row = dict(
            format="premisewire/build-publications/1",
            **scope,
            question=deepcopy(self.original),
            first=positions,
        )
        state = dict(
            format="premisewire/build-authority/1",
            generation=revision,
            context=digest(self.context),
            grant=dict(format="premisewire/build-lookup/1", **scope, record=digest(row)),
            permission=dict(format="premisewire/build-archive/1", **scope, target="a" * 64),
        )
        return state, row

    def check(self):
        return refresh_build_answer(*self.inputs, **self.options)

    def test_verification_checks_the_live_archive_again_and_reproduces_both_samples(self):
        result = self.check()
        self.assertEqual(
            result,
            dict(
                format="premisewire/build-refresh/1",
                bookmark=digest(self.saved),
                opening=digest(self.active),
                closing=digest(self.active),
                status="current",
                current=decode(self.previous),
            ),
        )
        self.lookup.assert_called_once_with(self.active["permission"])
        self.assertIsNot(self.lookup.call_args.args[0], self.active["permission"])
        self.assertEqual(verify_build_refresh(raw(result), *self.inputs, **self.options), result)
        text = render_build_refresh(raw(result), *self.inputs, **self.options)
        self.assertIn("the same", text)
        self.assertEqual(self.lookup.call_count, 3)
        self.assertEqual(self.authority.call_count, 6)
        for private in ("sensitive-source", "11340", "11341", "Unit", "checkout"):
            self.assertNotIn(private, text + canonical(result))

    def test_revisions_can_renew_reverse_or_remove_support_without_rewriting_history(self):
        before = raw([self.saved, self.context, self.a, self.b])
        for positions, relation, evidence in [
            ([1, 2], "before", "same"),
            ([2, 2], "together", "different"),
            ([2, 1], "after", "different"),
            ([None, None], None, "uncertain"),
        ]:
            self.authority.return_value, self.lookup.return_value = self.authorized(2, positions)
            result = self.check()
            self.assertEqual(result["status"], "replaced")
            self.assertEqual(result["current"]["answer"], relation)
            self.assertEqual(result["current"]["updated"]["evidence"], evidence)
            self.assertNotEqual(result["current"]["grant"], self.saved["grant"])
            self.assertEqual(before, raw([self.saved, self.context, self.a, self.b]))
            self.assertEqual(decode(self.previous)["updated"]["evidence"], "same")

    def test_no_read_after_permission_loss_or_a_new_capture(self):
        extra = pin_build(self.a, [*self.b, self.b[-1]], left_mode="commits")
        denied = dict(self.active, grant=None, permission=None, generation=2)
        for state, status in [
            (denied, "withdrawn"),
            (dict(denied, context=digest(extra)), "recaptured"),
            (dict(self.active, context=digest(extra)), "recaptured"),
        ]:
            self.authority.return_value = state
            doc = self.check()
            self.assertEqual(doc["status"], status)
            self.assertIsNone(doc["current"])
            self.assertNotIn("same", canonical(doc))
        self.assertEqual(self.authority.call_count, 6)
        self.lookup.assert_not_called()

    def test_bad_row_and_unreachable_host_cannot_fall_back_to_a_cached_answer(self):
        for bad in [
            None,
            [],
            dict(self.row, first=[1, 2]),
            dict(self.row, extra=True),
            OSError("private"),
        ]:
            self.lookup.side_effect = [bad]
            result = self.check()
            self.assertEqual(result["status"], "unavailable")
            self.assertIsNone(result["current"])
            self.assertNotIn("private", canonical(result))
        self.assertEqual(self.authority.call_count, 10)

    def test_mutating_authority_object_and_withdrawing_during_lookup(self):
        opening = digest(self.active)

        def revoke(permission):
            permission.clear()
            self.active.update(generation=2, grant=None, permission=None)
            return self.row

        self.lookup.side_effect = revoke
        reply = self.check()
        self.assertEqual(reply["opening"], opening)
        self.assertEqual(reply["closing"], digest(self.active))
        self.assertEqual(reply["status"], "changed")
        self.assertIsNone(reply["current"])

    def test_different_generation_alone_invalidates_equal_answers_even_on_replay(self):
        packet = raw(self.check())
        later = dict(self.active, generation=3)
        self.authority.side_effect = [self.active, later, later, later]
        changed = self.check()
        self.assertEqual(changed["status"], "changed")
        self.assertIsNone(changed["current"])
        with self.assertRaises(WireError):
            verify_build_refresh(packet, *self.inputs, **self.options)

    def test_change_during_an_outage_or_while_denied_takes_precedence(self):
        denied = dict(self.active, generation=2, grant=None, permission=None)
        self.authority.side_effect = [denied, self.active, self.active, denied]
        self.lookup.side_effect = OSError("private")
        for _ in range(2):
            result = self.check()
            self.assertEqual(result["status"], "changed")
            self.assertIsNone(result["current"])
        self.lookup.assert_called_once()

    def test_invalid_first_or_last_authority_is_a_host_error(self):
        permit = self.active["permission"]
        grant = self.active["grant"]
        for bad in [
            None,
            [],
            {},
            OSError("private"),
            dict(self.active, private=0),
            dict(self.active, permission=None),
            dict(self.active, grant=None),
            dict(self.active, context="A" * 64),
            dict(self.active, generation=1.0),
            dict(self.active, generation=True),
            dict(self.active, generation=2**53),
            dict(self.active, grant=dict(grant, record="b" * 64)),
            dict(self.active, permission=dict(permit, archive="other")),
            dict(self.active, permission=dict(permit, revision=2)),
            dict(self.active, permission=dict(permit, target="a" * 65)),
            dict(self.active, permission=dict(permit, explanation="b" * 64)),
            dict(self.active, context="a" * 4097),
        ]:
            for states in ([bad], [self.active, bad]):
                self.lookup.reset_mock()
                self.authority.side_effect = states
                with self.assertRaises(WireError) as caught:
                    self.check()
                self.assertNotIn("private", str(caught.exception))
                self.assertEqual(self.lookup.call_count, len(states) - 1)

    def test_prior_revision_cannot_replace_a_more_recent_acceptance(self):
        active, row = self.authorized(2, [55, 56])
        opts = dict(expected=self.context, grant=active["grant"], lookup=lambda: row)
        previous = raw(answer_build(*self.inputs[1:], **opts))
        bookmark = bookmark_build_answer(previous, *self.inputs[1:], **opts)
        with self.assertRaises(WireError):
            refresh_build_answer(
                previous, *self.inputs[1:], **dict(self.options, bookmark=bookmark)
            )
        self.lookup.assert_not_called()

    def test_reject_unrelated_or_altered_history_before_asking_for_access(self):
        for changed in [
            b"",
            None,
            bytearray(self.previous),
            b"x" * 4097,
            self.previous + b"\n",
            self.explanation,
        ]:
            with self.assertRaises(WireError):
                refresh_build_answer(changed, *self.inputs[1:], **self.options)
        for bad in [
            None,
            dict(self.saved, grant="f" * 64),
            dict(self.saved, archive="a\n"),
            dict(self.saved, revision=True),
            dict(self.saved, extra=None),
        ]:
            with self.assertRaises(WireError):
                refresh_build_answer(*self.inputs, **dict(self.options, bookmark=bad))
        # A digest alone cannot turn a fabricated branch into a valid historical packet.
        altered = dict(decode(self.previous), answer="after")
        with self.assertRaises(WireError):
            refresh_build_answer(
                raw(altered),
                *self.inputs[1:],
                **dict(self.options, bookmark=dict(self.saved, answer=digest(altered))),
            )
        self.authority.assert_not_called()
        self.lookup.assert_not_called()

    def test_original_inputs_must_survive_each_callback(self):
        def change_history():
            self.b.append(self.b[-1])
            return self.active

        self.authority.side_effect = change_history
        with self.assertRaises(WireError):
            self.check()
        self.lookup.assert_not_called()
        self.b.pop()
        self.authority.side_effect = None

        def change_bookmark(_):
            self.saved["revision"] = 2
            return self.row

        self.lookup.side_effect = change_bookmark
        with self.assertRaises(WireError):
            self.check()

    def test_receiver_refuses_a_modified_report_and_a_real_report_after_withdrawal(self):
        result = self.check()
        for key in result:
            with self.assertRaises(WireError):
                verify_build_refresh(raw(dict(result, **{key: None})), *self.inputs, **self.options)
        self.authority.return_value = dict(self.active, generation=2, grant=None, permission=None)
        self.lookup.reset_mock()
        with self.assertRaises(WireError):
            verify_build_refresh(raw(result), *self.inputs, **self.options)
        self.lookup.assert_not_called()

    def test_oversized_or_empty_packet_never_opens_the_archive(self):
        for packet in [b"", b"x" * 4097, bytearray(b"{}"), None]:
            with self.assertRaises(WireError):
                verify_build_refresh(packet, *self.inputs, **self.options)
        self.authority.assert_not_called()
        self.lookup.assert_not_called()
