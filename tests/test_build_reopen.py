"""Check live permissions and exact packet binding at each two-answer review boundary."""

import unittest
from copy import deepcopy
from itertools import product
from unittest.mock import Mock

from experiments.build_reopen.__main__ import inputs, raw
from experiments.build_reopen.cases import cases
from experiments.build_reopen.policies import Host
from premisewire import (
    WireError,
    bookmark_build_followup,
    refresh_build_followup,
    verify_build_followup_refresh,
)
from premisewire.protocol import _hash


class Reopen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = {c["name"]: c for c in cases()}

    def setUp(self):
        self.case = deepcopy(self.fixtures["two-before"])
        self.args = inputs(self.case)
        self.expected = self.case["host"]
        self.bookmark = deepcopy(self.case["bookmark"])
        self.pair = deepcopy(self.bookmark["authority"])
        self.rows = deepcopy(self.case["old"]["rows"])
        self.options = dict(
            expected=self.expected,
            bookmark=self.bookmark,
            authority=Mock(return_value=self.pair),
            lookup=Mock(return_value=self.rows["first"]),
            next_lookup=Mock(return_value=self.rows["second"]),
        )

    def check(self, **changes):
        return refresh_build_followup(*self.args, **dict(self.options, **changes))

    def accept(self, **changes):
        opts = dict(self.options, **changes)
        del opts["bookmark"]
        return bookmark_build_followup(*self.args, **opts)

    def test_exact_bookmark_and_current_reply_with_private_fields_omitted(self):
        bookmark = self.accept()
        self.assertEqual(bookmark, self.bookmark)
        self.assertLessEqual(len(raw(bookmark)), 4096)
        self.assertEqual(self.options["authority"].call_count, 4)
        self.assertEqual(self.options["lookup"].call_count, 2)
        self.assertEqual(self.options["next_lookup"].call_count, 1)
        result = self.check()
        self.assertEqual(result["samples"], [_hash(self.pair)] * 4)
        self.assertEqual(result["bookmark"], _hash(bookmark))
        self.assertEqual(result["current"], self.case["old"]["answer"])
        self.assertIsNone(result["first"])
        wire = raw(result)
        self.assertLessEqual(len(wire), 4096)
        for key in ("first", "second"):
            permission = self.pair[key]["permission"]
            for private in (
                permission["archive"],
                permission["target"],
                self.pair[key]["grant"]["record"],
            ):
                self.assertNotIn(private.encode(), wire)
        self.assertEqual(verify_build_followup_refresh(wire, *self.args, **self.options), result)
        bookmark["authority"]["first"].clear()
        self.assertEqual(self.pair, self.bookmark["authority"])

    def test_original_bytes_are_bound_before_any_callback(self):
        for index in range(4):
            for data in (
                None,
                b"",
                self.args[index] + b"\n",
                b"x" * 4097,
                bytearray(self.args[index]),
            ):
                args = list(self.args)
                args[index] = data
                with self.assertRaises(WireError):
                    refresh_build_followup(*args, **self.options)
        for key in ("context", "explanation", "plan", "answer", "first", "extra"):
            with self.assertRaises(WireError):
                self.check(bookmark=dict(self.bookmark, **{key: "0" * 64}))
        for data in (None, b"", b"x" * 4097, bytearray(b"x")):
            with self.assertRaises(WireError):
                verify_build_followup_refresh(data, *self.args, **self.options)
        self.options["authority"].assert_not_called()

    def test_tampered_counts_cannot_be_blessed_by_rehashing_bookmark(self):
        for index, key in enumerate(("answer", "plan", "first")):
            fake = deepcopy(self.case["old"][key])
            if key == "plan":
                fake["candidates"] = True
            else:
                fake["updated"]["shared"] = False
            args = list(self.args)
            args[index] = raw(fake)
            bookmark = dict(self.bookmark, **{key: _hash(fake)})
            with self.assertRaises(WireError):
                refresh_build_followup(*args, **dict(self.options, bookmark=bookmark))
        for key in ("first", "second"):
            bookmark = deepcopy(self.bookmark)
            bookmark["authority"][key]["grant"]["record"] = "d" * 64
            with self.assertRaises(WireError):
                self.check(bookmark=bookmark)
        self.options["authority"].assert_not_called()

    def test_each_permission_and_record_must_match_exactly(self):
        for key in ("first", "second"):
            for field, value in (
                ("generation", True),
                ("generation", 2**53),
                ("generation", 0),
                ("grant", None),
                ("permission", None),
                ("context", "abc"),
                ("extra", 1),
            ):
                pair = deepcopy(self.pair)
                pair[key][field] = value
                with self.assertRaises(WireError):
                    self.check(authority=lambda pair=pair: pair)
            for field, value in (
                ("target", "1" * 64),
                ("record", "2" * 64),
                ("explanation", "3" * 64),
                ("revision", True),
                ("archive", "other"),
            ):
                pair = deepcopy(self.pair)
                pair[key]["generation"] += 1
                for part in ("grant", "permission"):
                    if field in pair[key][part]:
                        pair[key][part][field] = value
                with self.assertRaises(WireError):
                    self.check(authority=lambda pair=pair: pair)
        for value in (None, {}, dict(self.pair, extra=1), dict(self.pair, extra="x" * 5000)):
            with self.assertRaises(WireError):
                self.check(authority=lambda value=value: value)
        self.options["lookup"].assert_not_called()
        self.options["next_lookup"].assert_not_called()

    def test_revision_cannot_advance_without_new_generation_or_roll_back(self):
        for key in ("first", "second"):
            opening = deepcopy(self.pair)
            for part in ("permission", "grant"):
                opening[key][part]["revision"] += 1
            with self.assertRaises(WireError):
                self.check(authority=lambda opening=opening: opening)
            bookmark = deepcopy(self.bookmark)
            bookmark["authority"][key]["generation"] = 10
            with self.assertRaises(WireError):
                self.check(bookmark=bookmark)
        self.options["lookup"].assert_not_called()

    def test_same_desk_split_approval_does_not_open_either_archive(self):
        c = deepcopy(self.fixtures["chain-before"])
        pair = deepcopy(c["old"]["authority"])
        pair["second"]["permission"]["target"] = "1" * 64
        for opts in (dict(), dict(bookmark=dict(c["bookmark"], authority=pair))):
            method = refresh_build_followup if opts else bookmark_build_followup
            with self.assertRaises(WireError):
                method(
                    *inputs(c),
                    expected=c["host"],
                    authority=lambda pair=pair: pair,
                    lookup=self.options["lookup"],
                    next_lookup=self.options["next_lookup"],
                    **opts,
                )
        self.options["lookup"].assert_not_called()

    def test_changed_authority_after_any_attempt_stops_all_further_lookups(self):
        for at, key in product((1, 2, 3), ("first", "second")):
            opening = deepcopy(self.pair)
            reads = []

            def read(name, at=at, key=key, opening=opening, reads=reads):
                reads.append(name)
                if at == len(reads):
                    opening[key]["generation"] += 1
                return self.rows[name]

            result = self.check(
                authority=lambda state=opening: state,
                lookup=lambda _, read=read: read("first"),
                next_lookup=lambda _, read=read: read("second"),
            )
            self.assertEqual(reads, ["first", "second", "first"][:at])
            self.assertEqual(result["status"], "changed")
            self.assertEqual(result["samples"], [_hash(self.pair)] * at + [_hash(opening)])
            self.assertIsNone(result["current"])
            self.assertIsNone(result["first"])

    def test_replaced_first_never_calls_the_second_archive(self):
        trial = next(t for t in self.case["trials"] if t["name"] == "first-correction")
        host = Host(trial)
        result = self.check(**host.callbacks())
        self.assertEqual(host.reads, "A1A")
        self.assertEqual(result["first"], trial["first"])
        self.assertEqual(result["status"], "replan")
        self.assertIsNone(result["current"])

    def test_callback_cannot_change_pinned_inputs_during_a_check(self):
        for at in range(1, 8):
            c = deepcopy(self.case)
            saved = deepcopy(self.bookmark)
            calls = []

            def callback(which, at=at, c=c, saved=saved, calls=calls):
                calls.append(which)
                if len(calls) == at:
                    if at % 3 == 0:
                        c["series"][0].append(c["series"][0][-1])
                    elif at % 3 == 1:
                        saved["authority"]["first"]["generation"] = True
                    else:
                        c["host"]["required"] = tuple(c["host"]["required"])
                return self.pair if which == "A" else self.rows[which]

            with self.assertRaises(WireError):
                refresh_build_followup(
                    *inputs(c),
                    expected=c["host"],
                    bookmark=saved,
                    authority=lambda f=callback: f("A"),
                    lookup=lambda _, f=callback: f("first"),
                    next_lookup=lambda _, f=callback: f("second"),
                )
            self.assertEqual(len(calls), at)

    def test_permission_argument_is_a_copy_and_last_record_is_live(self):
        def lookup(permission):
            permission.clear()
            return self.rows["first"]

        self.assertEqual(self.check(lookup=lookup)["status"], "current")
        self.assertEqual(self.pair, self.bookmark["authority"])
        replaced = dict(self.rows["first"], first=[32, 33])
        result = self.check(lookup=Mock(side_effect=[self.rows["first"], replaced]))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(len(result["samples"]), 4)
        self.assertIsNone(result["current"])

    def test_failures_never_expose_private_diagnostic_or_revive_old_reply(self):
        for key in ("authority", "lookup", "next_lookup"):
            failed = {key: Mock(side_effect=OSError("PRIVATE-DESK"))}
            with self.assertRaises(WireError) as caught:
                self.accept(**failed)
            self.assertNotIn("PRIVATE", str(caught.exception))
            if key == "authority":
                with self.assertRaises(WireError):
                    self.check(**failed)
            else:
                result = self.check(**failed)
                self.assertEqual(result["status"], "unavailable")
                self.assertIsNone(result["current"])
                self.assertNotIn(b"PRIVATE", raw(result))

    def test_saved_reply_cannot_be_reused_after_reapproval(self):
        wire = raw(self.check())
        self.pair["first"]["generation"] += 1
        self.assertEqual(self.check()["status"], "current")
        with self.assertRaises(WireError):
            verify_build_followup_refresh(wire, *self.args, **self.options)
        self.pair["first"].update(permission=None, grant=None)
        self.options["lookup"].reset_mock()
        with self.assertRaises(WireError):
            verify_build_followup_refresh(wire, *self.args, **self.options)
        self.options["lookup"].assert_not_called()
