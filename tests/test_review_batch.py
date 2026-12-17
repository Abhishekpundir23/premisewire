"""One validated history, independently scoped decisions and no partial results."""

import copy
import itertools
import unittest
from unittest.mock import Mock, patch

from premisewire import WireError, canonical
from premisewire.observer import _checked, _digest, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.recheck import MAX_REVIEWS, _batch, assess_review, assess_reviews

CASES = {case["id"]: case for case in demo_plan()["cases"]}
A = CASES["run-08-1"]["before"]
B = CASES["run-08-1"]["after"]
C = CASES["run-08-2"]["after"]


def feed(*rows):
    return build_feed(case_id="desk", samples=list(rows))


def note(name, *opening, select="both", baseline=A):
    return dict(
        id=name,
        opening=dict(
            case="desk",
            revision=len(opening),
            fingerprint=opening[-1]["fingerprint"],
            digest=feed(*opening)["digest"],
        ),
        baseline=baseline["fingerprint"],
        select=select,
        confirmed=select,
        grant=select,
    )


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.target = feed(A, B, C)
        self.opts = dict(case_id="desk", expected=self.target["digest"])
        self.first = note("first", A)
        self.later = note("later", A, B, select="receipt")
        self.new = note("new", A, B, select="receipt", baseline=B)

    def test_single_validation_different_questions_and_distinct_results(self):
        notes = [self.new, self.first, self.later, self.first | {"id": "another"}]
        before = copy.deepcopy(notes)
        load = Mock(return_value=self.target)
        with (
            patch("premisewire.recheck._checked", wraps=_checked) as validate,
            patch("premisewire.recheck._digest", wraps=_digest) as prefix,
        ):
            decisions = _batch(load, notes=notes, **self.opts)
            load.assert_called_once_with()
            self.assertEqual(validate.call_count, 1)
            self.assertEqual(prefix.call_count, 2)
        self.assertEqual(
            decisions,
            [
                dict(id="new", action="ask", reason="changed", changed=["receipt_current"]),
                dict(
                    id="first",
                    action="ask",
                    reason="changed",
                    changed=["receipt_current", "status"],
                ),
                dict(id="later", action="retain", reason="unchanged", changed=[]),
                dict(
                    id="another",
                    action="ask",
                    reason="changed",
                    changed=["receipt_current", "status"],
                ),
            ],
        )
        self.assertEqual(notes, before)
        decisions[1]["changed"].clear()
        self.assertEqual(decisions[3]["changed"], ["receipt_current", "status"])

    def test_all_access_choices_match_individual_checks_even_reordered(self):
        fields = ["status", "receipt", "both"]
        options = itertools.product(fields, [*fields, "none"], [*fields, None])
        notes, truth = [], []
        for i, (select, grant, confirmed) in enumerate(options):
            item = note(f"item-{i}", A, select=select) | dict(grant=grant, confirmed=confirmed)
            notes.append(item)
            single = item.copy()
            key = single.pop("id")
            truth.append(dict(id=key, **assess_review(self.target, **self.opts, **single)))
        wire = canonical(self.target)
        for message in [self.target, wire, (wire + "\n").encode()]:
            self.assertEqual(assess_reviews(message, notes=notes, **self.opts), truth)
            self.assertEqual(assess_reviews(message, notes=notes[::-1], **self.opts), truth[::-1])

    def test_gated_openings_never_use_neighbor_authority(self):
        held = [
            self.first | dict(grant="status", baseline=C["fingerprint"]),
            self.new | dict(confirmed=None, opening=self.new["opening"] | dict(digest="c" * 64)),
            self.later | dict(confirmed="both", opening=self.later["opening"] | dict(revision=240)),
        ]
        truth = [
            dict(id="first", action="deny", reason="denied", changed=[]),
            dict(id="new", action="ask", reason="unconfirmed", changed=[]),
            dict(id="later", action="ask", reason="mismatch", changed=[]),
        ]
        load = Mock(side_effect=AssertionError("feed read before authority"))
        self.assertEqual(_batch(load, notes=held, **self.opts), truth)
        load.assert_not_called()
        allowed = note("allowed", A, select="status")
        decisions = assess_reviews(self.target, notes=[allowed, *held], **self.opts)
        self.assertEqual(decisions[1:], truth)
        self.assertEqual(decisions[0]["changed"], ["status"])

    def test_snapshot_precedes_feed_access(self):
        notes = [self.first, self.later, self.new]
        expected = assess_reviews(self.target, notes=notes, **self.opts)

        def changed_during_read():
            notes[1]["opening"]["fingerprint"] = A["fingerprint"]
            notes[2].update(grant="none", id="changed")
            notes.reverse()
            return self.target

        self.assertEqual(_batch(changed_during_read, notes=notes, **self.opts), expected)

    def test_invalid_metadata_anywhere_prevents_loading(self):
        bad = [
            None,
            {},
            [],
            (self.first,),
            [None],
            [1],
            [False],
            [self.first, self.first | dict(grant="none")],
            [self.first, self.new | dict(extra=0)],
            [self.first, {k: v for k, v in self.new.items() if k != "confirmed"}],
            [self.first | dict(id=f"item-{i}") for i in range(MAX_REVIEWS + 1)],
        ]
        for field, values in {
            "id": ["", True, "A", "a\n", "9", "a" * 49, "a.b", "é"],
            "select": [None, "none", []],
            "grant": [True, "all", {}],
            "confirmed": ["missing", False, "none"],
            "opening": [{}, self.new["opening"] | dict(case="other")],
            "baseline": [None, "A" * 64],
        }.items():
            bad.extend([self.first, self.new | {field: value}] for value in values)
        loader = Mock(side_effect=AssertionError("loaded early"))
        for i, notes in enumerate(bad):
            with self.subTest(index=i), self.assertRaises(WireError):
                _batch(loader, notes=notes, **self.opts)
        loader.assert_not_called()

    def test_max_queue_and_no_cross_call_cache(self):
        notes = [self.first | dict(id=f"item-{i}") for i in range(MAX_REVIEWS)]
        notes[-1]["id"] = "a" * 48
        rows = assess_reviews(self.target, **self.opts, notes=notes)
        self.assertEqual(len(rows), 256)
        self.assertEqual(rows[-1]["id"], "a" * 48)
        self.target["samples"][1]["status"] = "supported"
        with self.assertRaises(WireError):
            assess_reviews(self.target, **self.opts, notes=notes)

    def test_cached_prefix_is_checked_against_every_eligible_row(self):
        for bad in [
            self.new | dict(opening=self.new["opening"] | dict(digest="a" * 64)),
            self.new | dict(opening=self.new["opening"] | dict(fingerprint=A["fingerprint"])),
            self.new | dict(baseline=C["fingerprint"]),
            note("fork", A, None, C),
            note("ahead", A, B, C, None, C),
        ]:
            with self.subTest(key=bad["id"]), self.assertRaisesRegex(WireError, bad["id"]):
                assess_reviews(self.target, **self.opts, notes=[self.later, bad])

    def test_outage_boundaries_preserve_repeated_fingerprints(self):
        notes = [
            note("before", A),
            note("after", A, None, A),
            note("late", A, None, A, B, baseline=B),
        ]
        for last, reasons in [
            (C, ["interrupted", "changed", "changed"]),
            (None, ["unavailable"] * 3),
        ]:
            target = feed(A, None, A, B, last)
            rows = assess_reviews(target, case_id="desk", expected=target["digest"], notes=notes)
            self.assertEqual([r["reason"] for r in rows], reasons)

    def test_wrong_pin_or_feed_is_rejected_even_with_only_one_eligible_row(self):
        notes = [self.later | dict(grant="none"), self.first]
        for msg in [feed(A, B), b"bad", canonical(self.target) + "\n\n"]:
            with self.assertRaises(WireError):
                assess_reviews(msg, **self.opts, notes=notes)
        with self.assertRaises(WireError):
            assess_reviews(self.target, case_id="desk", expected="1" * 64, notes=notes)
