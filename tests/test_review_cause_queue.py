"""The host controls queue membership, order and which histories may be opened."""

import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from examples.review_updates_demo import _history, _notes, fixtures
from premisewire import WireError, canonical, recheck
from premisewire.observer import build_feed
from premisewire.review_cause import (
    MAX_CAUSES,
    _explain_many,
    _verify_many,
    explain_review,
    explain_reviews,
    verify_review_cause,
    verify_review_causes,
)


def reviews():
    feed, notes = fixtures()
    status, receipt, both = [dict(n, version=1) for n in notes]
    queue = [
        dict(reviewer="mira", note=status),
        dict(reviewer="dev", note=deepcopy(status)),
        dict(reviewer="mira", note=receipt),
        dict(reviewer="dev", note=both),
        dict(reviewer="jo", note=dict(status, version=2, grant="none")),
    ]
    return feed, dict(case_id="desk", expected=feed["digest"]), queue


class CauseQueue(unittest.TestCase):
    def setUp(self):
        self.feed, self.host, self.queue = reviews()
        self.rows = explain_reviews(self.feed, **self.host, reviews=self.queue)
        self.wire = canonical(self.rows).encode()

    def test_one_snapshot_in_order_and_existing_packets_in_both_directions(self):
        feed = canonical(self.feed).encode()
        singles = [explain_review(feed, **self.host, **r) for r in self.queue]
        original = deepcopy(self.queue)
        wire = b"[" + b",".join(canonical(r).encode() for r in singles) + b"]"
        self.assertEqual(wire, self.wire)
        for data in (wire, wire + b"\n", wire.decode(), wire.decode() + "\n"):
            with patch.object(recheck, "_checked", wraps=recheck._checked) as checked:
                rows = verify_review_causes(data, feed, **self.host, reviews=self.queue)
                self.assertEqual(checked.call_count, 1)
            self.assertEqual(rows, singles)
            for row, review in zip(rows, self.queue, strict=True):
                self.assertEqual(
                    verify_review_cause(canonical(row), feed, **self.host, **review), row
                )
        self.assertEqual(self.queue, original)

    def test_equal_events_for_different_people_have_distinct_bindings(self):
        a, b = self.rows[:2]
        self.assertEqual(a["cause"], b["cause"])
        self.assertNotEqual(a["context"], b["context"])
        self.assertNotIn(b"mira", self.wire)
        self.assertNotIn(b"brief", self.wire)
        a["cause"]["fields"]["status"][0] = "changed"
        self.assertNotEqual(a["cause"], b["cause"])
        self.assertEqual(explain_reviews(self.feed, **self.host, reviews=[self.queue[1]]), [b])

    def test_reject_whole_batch_when_membership_or_order_differs(self):
        a, b, *rest = self.rows
        for bad in (
            [b, a, *rest],
            [b, b, *rest],
            self.rows[:-1],
            self.rows + [a],
            self.rows[:-1] + [dict(self.rows[-1], attention="clear")],
            [dict(a, context=b["context"]), b, *rest],
            [],
            a,
        ):
            with self.assertRaises(WireError):
                verify_review_causes(canonical(bad), self.feed, **self.host, reviews=self.queue)
        # Changing order is valid only when both independent host queues agree.
        reverse = list(reversed(self.queue))
        reordered = verify_review_causes(
            canonical(self.rows[::-1]), self.feed, **self.host, reviews=reverse
        )
        self.assertEqual(reordered, self.rows[::-1])

    def test_contexts_with_new_grants_versions_or_prior_displays(self):
        original = self.queue[0]["note"]
        for change in (dict(grant="both"), dict(confirmed=None), dict(version=2), dict(seen=None)):
            altered = self.queue.copy()
            altered[0] = dict(reviewer="mira", note=original | change)
            current = explain_reviews(self.feed, **self.host, reviews=altered)
            self.assertEqual(current[1:], self.rows[1:])
            self.assertNotEqual(current[0]["context"], self.rows[0]["context"])
            with self.assertRaises(WireError):
                verify_review_causes(self.wire, self.feed, **self.host, reviews=altered)
        advanced = build_feed(case_id="desk", samples=_history()[:6])
        with self.assertRaises(WireError):
            verify_review_causes(
                self.wire, advanced, case_id="desk", expected=advanced["digest"], reviews=self.queue
            )

    def test_no_early_success_before_bad_last_prefix_or_baseline(self):
        note = self.queue[0]["note"]
        for bad in [
            dict(baseline="f" * 64, seen=None),
            dict(opening=dict(note["opening"], digest="f" * 64), seen=None),
        ]:
            queue = self.queue + [dict(reviewer="final", note=note | bad)]
            with self.assertRaises(WireError):
                explain_reviews(self.feed, **self.host, reviews=queue)

    def test_freeze_all_inputs_before_one_read(self):
        def load():
            for review in self.queue:
                review["note"]["opening"].clear()
                review["note"]["seen"].clear()
                review["reviewer"] = "someone"
            self.queue.clear()
            return self.feed

        reader = Mock(side_effect=load)
        results = _verify_many(self.wire, reader, **self.host, reviews=self.queue)
        reader.assert_called_once_with()
        self.assertEqual(results, self.rows)

    def test_invalid_late_metadata_blocks_all_evidence_io(self):
        row = self.queue[0]
        invalid = [
            row,
            dict(row, note=dict(row["note"], instance="new", seen=None, version=2)),
            dict(row, reviewer="Wrong"),
            dict(row, reviewer=""),
            dict(row, extra=True),
            None,
            True,
            dict(reviewer="last", note=dict(row["note"], version=True)),
            dict(
                reviewer="last",
                note=dict(row["note"], seen=dict(row["note"]["seen"], tag="d" * 64)),
            ),
        ]
        blocked = Mock(side_effect=AssertionError("opened evidence during preflight"))
        for reviews_ in (
            [],
            None,
            tuple(self.queue),
            [row] * 257,
            *(self.queue + [bad] for bad in invalid),
        ):
            with self.assertRaises(WireError):
                _explain_many(blocked, **self.host, reviews=reviews_)
        blocked.assert_not_called()

    def test_mixed_grants_do_not_validate_withheld_openings_against_feed(self):
        held = dict(self.queue[-1]["note"], baseline="f" * 64, seen=None)
        row = dict(reviewer="extra", note=held)
        expected = explain_review(None, **row, **self.host)
        self.assertEqual(expected["cause"], dict(kind="withheld"))
        mixed = explain_reviews(self.feed, **self.host, reviews=self.queue + [row])
        self.assertEqual(mixed, [*self.rows, expected])
        self.assertNotIn("fields", expected["cause"])

    def test_withheld_only_never_loads_and_still_requires_exact_order(self):
        held = [
            dict(reviewer=f"desk-{i}", note=dict(self.queue[-1]["note"], confirmed=c))
            for i, c in enumerate([None, "both", "status"])
        ]
        read = Mock(side_effect=AssertionError("loaded withheld feed"))
        rows = _explain_many(read, **self.host, reviews=held)
        self.assertEqual(_verify_many(canonical(rows), read, **self.host, reviews=held), rows)
        with self.assertRaises(WireError):
            _verify_many(canonical(rows[::-1]), read, **self.host, reviews=held)
        read.assert_not_called()

    def test_no_shared_history_across_invocations_or_invalid_suffix(self):
        for sample in (0, -1):
            bad = deepcopy(self.feed)
            bad["samples"][sample]["jobs"].clear()
            with self.assertRaises(WireError):
                verify_review_causes(self.wire, bad, **self.host, reviews=self.queue)
        self.assertEqual(
            verify_review_causes(self.wire, self.feed, **self.host, reviews=self.queue), self.rows
        )

    def test_isolate_original_receipts_and_display_positions(self):
        samples = _history()
        opening = build_feed(case_id="desk", samples=samples[:2])
        new = dict(
            case="desk", revision=2, digest=opening["digest"], fingerprint=samples[1]["fingerprint"]
        )
        note = dict(_notes(samples)[1], version=1, opening=new, seen=None)
        obsolete = dict(reviewer="a", note=note)
        current = dict(reviewer="b", note=dict(note, baseline=new["fingerprint"]))
        last = dict(reviewer="c", note=self.queue[2]["note"])
        for group in ([obsolete, current, last], [last, current, obsolete]):
            answers = explain_reviews(self.feed, **self.host, reviews=group)
            self.assertEqual(
                {r["reviewer"]: a["attention"] for r, a in zip(group, answers, strict=True)},
                {"a": "clear", "b": "new", "c": "open"},
            )

    def test_limit_and_single_eligible_feed_check(self):
        q = [dict(reviewer=f"r-{i}", note=self.queue[0]["note"]) for i in range(256)]
        with patch.object(recheck, "_checked", wraps=recheck._checked) as checked:
            packets = explain_reviews(self.feed, **self.host, reviews=q)
            self.assertEqual(checked.call_count, 1)
        self.assertEqual(len({p["context"] for p in packets}), 256)
        self.assertLess(len(canonical(packets)) + 1, MAX_CAUSES)
        self.assertEqual(
            verify_review_causes(canonical(packets), self.feed, **self.host, reviews=q), packets
        )
        with self.assertRaises(WireError):
            explain_reviews(self.feed, **self.host, reviews=q + [dict(q[0], reviewer="last")])

    def test_require_canonical_array_without_ambiguous_keys_or_extra_whitespace(self):
        for packet in (
            self.rows,
            None,
            b"\xff",
            self.wire + b" ",
            self.wire + b"\r\n",
            self.wire + b"\n\n",
            self.wire.replace(b'"cause":', b'"cause":null,"cause":', 1),
            self.wire.replace(b'"revision":4', b'"revision":4.0', 1),
        ):
            with self.assertRaises(WireError):
                verify_review_causes(packet, self.feed, **self.host, reviews=self.queue)
        blocked = Mock(side_effect=AssertionError("oversize packet opened feed"))
        for packet in (b"x" * (MAX_CAUSES + 1), "é" * (MAX_CAUSES // 2 + 1), "\udfff"):
            with self.assertRaises(WireError):
                _verify_many(packet, blocked, **self.host, reviews=self.queue)
        blocked.assert_not_called()
