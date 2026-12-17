"""A note can still need attention after its original change was already seen."""

import copy
import itertools
import unittest
from unittest.mock import Mock, patch

from premisewire import WireError, canonical
from premisewire.observer import _checked, build_feed
from premisewire.pilot_demo import _capture
from premisewire.protocol import _hash
from premisewire.recheck import _batch, assess_reviews, review_updates


def attempt(i, result):
    return _capture(7310001, "e" * 40, 84031, i, "success", result, "success")


A, B, C, D, E = [
    attempt(i, result)
    for i, result in enumerate(["success", "failure", "failure", "success", "failure"], 1)
]


def feed(*steps):
    return build_feed(case_id="desk", samples=list(steps))


def note(name="qa", *, select="status", opening=(A,), baseline=A):
    return dict(
        id=name,
        instance="first",
        select=select,
        grant=select,
        confirmed=select,
        opening=dict(
            case="desk",
            revision=len(opening),
            digest=feed(*opening)["digest"],
            fingerprint=opening[-1]["fingerprint"],
        ),
        baseline=baseline["fingerprint"],
        seen=None,
    )


def check(target, *notes):
    return review_updates(target, case_id="desk", expected=target["digest"], notes=list(notes))


def displayed(target, row):
    (result,) = check(target, row)
    return row | dict(seen=result["checkpoint"])


class DisplayChecks(unittest.TestCase):
    def test_same_instruction_distinguishes_a_repeat_from_a_restoration(self):
        item = note()
        states = []
        for target in [
            feed(A),
            feed(A, B),
            feed(A, B),
            feed(A, B, C),
            feed(A, B, C, D),
            feed(A, B, C, D, E),
        ]:
            (result,) = check(target, item)
            states.append(result["attention"])
            self.assertEqual(result["changed"], [] if len(states) == 1 else ["status"])
            item = item | dict(seen=result["checkpoint"])
        self.assertEqual(states, ["clear", "new", "open", "open", "new", "new"])
        # R3 and R5 both fail. A display of R4 was skipped.
        old = displayed(feed(A, B, C), note())
        self.assertEqual(check(feed(A, B, C, D, E), old)[0]["attention"], "new")

    def test_original_receipt_and_later_expansion(self):
        old = note("old", select="receipt", opening=(A, B))
        fresh = note("fresh", select="receipt", opening=(A, B), baseline=B)
        both = note("both", select="both", opening=(A, B), baseline=B)
        first = feed(A, B, C)
        rows = check(first, old, fresh, both)
        self.assertEqual([r["attention"] for r in rows], ["clear", "new", "new"])
        self.assertEqual(rows[-1]["changed"], ["receipt_current"])
        updates = check(feed(A, B, C, D), *(displayed(first, n) for n in (old, fresh, both)))
        self.assertEqual([r["attention"] for r in updates], ["clear", "open", "new"])
        self.assertEqual(updates[-1]["changed"], ["receipt_current", "status"])

    def test_each_new_gap_and_recovery_counts_without_detail(self):
        current = note()
        history = [A]
        for step, attention, reason in [
            (None, "new", "unavailable"),
            (None, "open", "unavailable"),
            (A, "new", "interrupted"),
            (B, "new", "interrupted"),
            (C, "open", "interrupted"),
            (None, "new", "unavailable"),
            (C, "new", "interrupted"),
        ]:
            history.append(step)
            (result,) = check(feed(*history), current)
            self.assertEqual(
                (result["attention"], result["reason"], result["changed"]), (attention, reason, [])
            )
            current = current | dict(seen=result["checkpoint"])
        self.assertEqual(check(feed(*history, None, C), current)[0]["attention"], "new")

    def test_changing_or_losing_access_does_not_reuse_a_previous_comparison(self):
        target = feed(A, B)
        current = displayed(target, note())
        for change, attention, reason in [
            (dict(grant="both"), "new", "changed"),
            (dict(grant="none"), "new", "denied"),
            ({}, "open", "denied"),
            (dict(confirmed=None), "new", "denied"),
            (dict(grant="status"), "new", "unconfirmed"),
            (dict(confirmed="both"), "new", "mismatch"),
            (dict(confirmed="status"), "new", "changed"),
            ({}, "open", "changed"),
        ]:
            current.update(change)
            (result,) = check(target, current)
            self.assertEqual((result["attention"], result["reason"]), (attention, reason))
            if reason != "changed":
                self.assertEqual(result["changed"], [])
                self.assertIsNone(result["checkpoint"]["digest"])
                self.assertIsNone(result["checkpoint"]["revision"])
            current["seen"] = result["checkpoint"]

    def test_access_matrix_agrees_with_batch_and_changes_only_its_own_row(self):
        target = feed(A, B)
        opts = dict(case_id="desk", expected=target["digest"])
        fields = ["status", "receipt", "both"]
        notes = [
            note(f"n-{i}", select=select) | dict(grant=grant, confirmed=confirmed)
            for i, (select, grant, confirmed) in enumerate(
                itertools.product(fields, [*fields, "none"], [*fields, None])
            )
        ]
        base = [{k: v for k, v in n.items() if k not in {"instance", "seen"}} for n in notes]
        decisions = assess_reviews(target, **opts, notes=base)
        rows = check(target, *notes)
        self.assertEqual(
            decisions,
            [{k: v for k, v in r.items() if k not in {"attention", "checkpoint"}} for r in rows],
        )
        self.assertTrue(all(row["attention"] == "new" for row in rows))
        saved = [n | dict(seen=row["checkpoint"]) for n, row in zip(notes, rows, strict=True)]
        repeated = review_updates(canonical(target).encode(), **opts, notes=saved[::-1])
        self.assertEqual(repeated, [r | dict(attention="open") for r in reversed(rows)])
        saved[-1]["grant"] = "status"
        self.assertEqual(check(target, *saved)[:-1], repeated[:0:-1])

    def test_no_evidence_read_for_withheld_notes_even_after_an_eligible_display(self):
        old = displayed(feed(A, B, C), note())
        hidden = old | dict(grant="none")
        load = Mock(side_effect=AssertionError("evidence read"))
        options = dict(case_id="desk", expected="0" * 64, updates=True)
        (result,) = _batch(load, notes=[hidden], **options)
        self.assertEqual(result["attention"], "new")
        self.assertEqual(result["changed"], [])
        self.assertEqual(check(feed(A), hidden, note("other"))[0], result)
        held = hidden | dict(seen=result["checkpoint"])
        self.assertEqual(_batch(load, notes=[held], **options)[0]["attention"], "open")
        load.assert_not_called()
        self.assertEqual(check(feed(A, B, C), held | dict(grant="both"))[0]["attention"], "new")

    def test_checkpoint_cannot_move_between_notes_or_lifetimes(self):
        target = feed(A, B, C)
        original = displayed(target, note(opening=(A, B)))
        for change in [
            dict(id="moved"),
            dict(instance="second"),
            dict(opening=note()["opening"]),
            dict(baseline=B["fingerprint"]),
            dict(select="both", grant="both", confirmed="both"),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(WireError, "checkpoint"):
                check(target, original | change)
        item = original | dict(instance="second", seen=None)
        self.assertEqual(check(feed(A, B, C, D), item)[0]["attention"], "new")

    def test_a_previous_display_must_be_on_this_branch_even_if_clear(self):
        original = displayed(feed(A, B), note())
        for target in [feed(A), feed(A, None, B), feed(A, D)]:
            for grant in ("status", "both"):
                with self.subTest(grant=grant), self.assertRaisesRegex(WireError, "qa.*prefix"):
                    check(target, note("valid"), original | dict(grant=grant))

    def test_malformed_host_records_stop_before_loading(self):
        target = feed(A, B, C)
        row = displayed(target, note(opening=(A, B)))
        seen = row["seen"]
        load = Mock(side_effect=AssertionError("evidence read"))
        invalid = [{}, True, [], canonical(seen), seen | dict(extra=1)]
        for key, values in dict(
            revision=[0, 1, 2, True, "3", None, 257],
            digest=[None, "0" * 64],
            tag=[None, "0" * 64],
            grant=["both", "", False, []],
            confirmed=[None, 1, "receipt"],
        ).items():
            invalid.extend(seen | {key: v} for v in values)
        # A matching tag alone does not make a held checkpoint an eligible one.
        for grant, rev, digest in [
            ("none", 3, target["digest"]),
            ("status", 1, feed(A)["digest"]),
            ("status", None, None),
        ]:
            tag = _hash(
                [
                    "premisewire/review-display/1",
                    "qa",
                    "first",
                    row["opening"],
                    row["baseline"],
                    "status",
                    grant,
                    "status",
                    rev,
                    digest,
                ]
            )
            invalid.append(seen | dict(grant=grant, revision=rev, digest=digest, tag=tag))
        rows = [row | dict(seen=s) for s in invalid]
        rows.extend(row | dict(instance=x) for x in ["", "A", "a" * 49, None, False, 1, "x\n"])
        rows.extend({k: v for k, v in row.items() if k != key} for key in row)
        rows.extend([row | dict(extra=None), row | dict(id="first")])
        for i, bad in enumerate(rows):
            with self.subTest(index=i), self.assertRaises(WireError):
                _batch(
                    load,
                    case_id="desk",
                    expected=target["digest"],
                    notes=[note("first"), bad],
                    updates=True,
                )
        load.assert_not_called()

    def test_snapshot_captured_before_loading_and_reordering(self):
        target = feed(A, B, C, D)
        notes = [displayed(feed(A, B), note(f"n-{i}")) for i in range(3)]
        notes[-1]["grant"] = "none"
        expected = check(target, *copy.deepcopy(notes))

        def mutate():
            notes[0]["seen"]["digest"] = "0" * 64
            notes[1]["opening"]["revision"] = 3
            notes[-1]["grant"] = "both"
            notes.reverse()
            return target

        with patch("premisewire.recheck._checked", wraps=_checked) as verify:
            result = _batch(
                mutate, case_id="desk", expected=target["digest"], notes=notes, updates=True
            )
            self.assertEqual(result, expected)
            self.assertEqual(verify.call_count, 1)

    def test_queue_limits_and_no_checkpoint_aliases(self):
        target = feed(A, B)
        notes = [note(f"n-{i}") for i in range(256)]
        with patch("premisewire.recheck._checked", wraps=_checked) as verify:
            rows = check(target, *notes)
            self.assertEqual(verify.call_count, 1)
        self.assertEqual(len(set(r["checkpoint"]["tag"] for r in rows)), 256)
        self.assertEqual(len(set(id(r["checkpoint"]) for r in rows)), 256)
        for invalid in ([], notes + [note("extra")], [notes[0], notes[0] | dict(instance="new")]):
            with self.assertRaises(WireError):
                check(target, *invalid)
