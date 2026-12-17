"""A receiver must recompute the earliest permitted event from its own host state."""

import copy
import unittest
from hashlib import sha256
from unittest.mock import Mock

from examples.review_updates_demo import _history, _notes, fixtures
from premisewire import WireError, canonical
from premisewire.observer import build_feed
from premisewire.recheck import review_updates
from premisewire.review_cause import _explain, _verify, explain_review, verify_review_cause


def target(samples, note, at=None):
    feed = build_feed(case_id="desk", samples=samples)
    shown = None
    if at:
        prior = build_feed(case_id="desk", samples=samples[:at])
        shown = review_updates(
            prior, case_id="desk", expected=prior["digest"], notes=[dict(note, seen=None)]
        )[0]["checkpoint"]
    return feed, dict(
        case_id="desk",
        reviewer="mira",
        expected=feed["digest"],
        note=dict(note, seen=shown, version=1),
    )


class ReviewCause(unittest.TestCase):
    def setUp(self):
        self.samples = _history()
        self.status, self.receipt, self.both = _notes(self.samples)
        self.feed, notes = fixtures()
        self.host = dict(
            case_id="desk",
            reviewer="mira",
            expected=self.feed["digest"],
            note=dict(notes[0], version=1),
        )

    def packet(self, feed, host):
        result = explain_review(feed, **host)
        self.assertEqual(set(result), {"format", "context", "attention", "cause"})
        self.assertEqual(result["format"], "premisewire/review-cause/1")
        context = [result["format"], "desk", host["expected"], host["reviewer"], host["note"]]
        self.assertEqual(result["context"], sha256(canonical(context).encode()).hexdigest())
        wire = canonical(result)
        self.assertEqual(verify_review_cause(wire, feed, **host), result)
        self.assertEqual(verify_review_cause((wire + "\n").encode(), feed, **host), result)
        return result

    def test_return_to_same_failure(self):
        result = self.packet(self.feed, self.host)
        self.assertEqual(result["attention"], "new")
        self.assertEqual(
            result["cause"],
            dict(kind="change", revision=4, fields={"status": ["refuted", "supported"]}),
        )
        for field in [
            "receipt",
            "fingerprint",
            "grant",
            "ticket",
            "mira",
            "brief",
            "opening",
            self.host["expected"],
        ]:
            self.assertNotIn(field, canonical(result))

    def test_first_event_only_and_simultaneous_fields(self):
        for note, fields in [
            (self.status, dict(status=["supported", "refuted"])),
            (self.receipt, dict(receipt_current=[True, False])),
            (self.both, dict(receipt_current=[True, False], status=["supported", "refuted"])),
        ]:
            result = self.packet(*target(self.samples, note))
            self.assertEqual(result["cause"], dict(kind="change", revision=2, fields=fields))
        samples = [self.samples[i] for i in [1, 2, 3]]
        opening = build_feed(case_id="desk", samples=samples[:1])
        first = samples[0]["fingerprint"]
        note = dict(
            self.both,
            baseline=first,
            opening=dict(self.both["opening"], fingerprint=first, digest=opening["digest"]),
        )
        # R2 expires the receipt. R3 changes the verdict.
        self.assertEqual(
            self.packet(*target(samples, note))["cause"],
            dict(kind="change", revision=2, fields=dict(receipt_current=[True, False])),
        )
        self.assertEqual(
            self.packet(*target(samples, note, 2))["cause"],
            dict(kind="change", revision=3, fields=dict(status=["refuted", "supported"])),
        )

    def test_open_and_clear_have_no_cause(self):
        for samples, note, display, attention in [
            (self.samples[:1], self.status, None, "clear"),
            (self.samples[:5], self.receipt, 2, "open"),
            (self.samples[:6], self.both, 6, "open"),
        ]:
            result = self.packet(*target(samples, note, display))
            self.assertEqual((result["attention"], result["cause"]), (attention, None))

    def test_original_receipt_already_obsolete_at_opening(self):
        opening = build_feed(case_id="desk", samples=self.samples[:2])
        note = dict(
            self.receipt,
            opening=dict(
                case="desk",
                revision=2,
                digest=opening["digest"],
                fingerprint=self.samples[1]["fingerprint"],
            ),
        )
        self.assertEqual(self.packet(*target(self.samples[:5], note, 3))["attention"], "clear")

    def test_gap_edges_never_name_fields(self):
        for at, kind, rev in [(5, "lost", 6), (6, "restored", 7)]:
            result = self.packet(*target(self.samples, self.both, at))
            self.assertEqual(result["cause"], dict(kind=kind, revision=rev))

    def test_grant_and_confirmation_controls_precede_field_changes(self):
        for change in (
            dict(grant="both"),
            dict(confirmed=None),
            dict(confirmed="both"),
            dict(grant="none"),
        ):
            host = self.host | dict(note=dict(self.host["note"], version=2, **change))
            self.assertEqual(self.packet(self.feed, host)["cause"], {"kind": "access"})
        denied = dict(self.status, grant="none")
        feed, host = target(self.samples[:5], denied, 2)
        self.assertEqual(self.packet(feed, host)["attention"], "open")
        restored = host | dict(note=dict(host["note"], grant="status", version=2))
        self.assertEqual(self.packet(feed, restored)["cause"], dict(kind="access"))

    def test_no_feed_io_on_withheld_or_revoked(self):
        load = Mock(side_effect=AssertionError("read forbidden"))
        for seen, kind in ((None, "withheld"), (self.host["note"]["seen"], "access")):
            for change in (dict(grant="receipt"), dict(confirmed=None), dict(confirmed="both")):
                host = self.host | dict(note=dict(self.host["note"], seen=seen, **change))
                result = _explain(load, **host)
                self.assertEqual((result["attention"], result["cause"]), ("new", dict(kind=kind)))
                self.assertEqual(_verify(canonical(result), load, **host), result)
                with self.assertRaises(WireError):
                    _verify(canonical(explain_review(self.feed, **self.host)), load, **host)
        load.assert_not_called()

    def test_same_visible_cause_different_valid_context(self):
        original = explain_review(self.feed, **self.host)
        note = self.host["note"]
        alternatives = [
            target(self.samples[:5], self.status, 2)[1],
            self.host | dict(reviewer="dev"),
            self.host | dict(note=dict(note, version=2)),
        ]
        for other in alternatives:
            new = explain_review(self.feed, **other)
            self.assertEqual(new["cause"], original["cause"])
            self.assertNotEqual(new["context"], original["context"])
            with self.assertRaises(WireError):
                verify_review_cause(canonical(original), self.feed, **other)

    def test_head_advance_even_when_first_event_is_unchanged(self):
        earlier, host = target(self.samples[:4], self.status, 3)
        original = explain_review(earlier, **host)
        self.assertEqual(original["cause"], explain_review(self.feed, **self.host)["cause"])
        with self.assertRaises(WireError):
            verify_review_cause(canonical(original), self.feed, **self.host)
        with self.assertRaises(WireError):
            verify_review_cause(canonical(original), self.feed, **host)

    def test_packet_checks_all_bytes_and_claims(self):
        original = explain_review(self.feed, **self.host)
        wire = canonical(original)
        for packet in (
            original,
            True,
            None,
            b"\xff",
            wire + " ",
            wire + "\n\n",
            wire + "\r\n",
            " " + wire,
            "\ud800",
            wire.replace('"cause":', '"cause":null,"cause":'),
            wire.replace('"revision":4', '"revision":4.0'),
            canonical(dict(original, cause=None)),
            canonical(dict(original, attention="open")),
            canonical(dict(original, extra=1)),
            canonical(dict(original, context="a" * 64)),
            canonical(dict(original, cause=dict(original["cause"], revision=5))),
            canonical(
                dict(
                    original,
                    cause=dict(original["cause"], fields={"status": ["supported", "refuted"]}),
                )
            ),
        ):
            with self.subTest(packet=repr(packet)[:50]), self.assertRaises(WireError):
                verify_review_cause(packet, self.feed, **self.host)
        for packet in ("ä" * 513, b"x" * 1025):
            with self.assertRaises(WireError):
                _verify(packet, Mock(side_effect=AssertionError("read feed")), **self.host)

    def test_bad_host_metadata_before_reading_feed(self):
        bad = [dict(reviewer=x) for x in ("", "Mira", "a" * 49, False)]
        note = self.host["note"]
        bad.extend(dict(note=dict(note, version=v)) for v in (True, 0, -1, 1.0, 2**53))
        bad.extend(
            dict(note=n)
            for n in [
                None,
                dict(note, extra=0),
                self.status,
                dict(note, instance="new"),
                dict(note, seen=dict(note["seen"], tag="0" * 64)),
            ]
        )
        for opt in bad:
            with self.assertRaises(WireError):
                _explain(Mock(side_effect=AssertionError("read feed")), **(self.host | opt))

    def test_forked_display_and_falsified_later_evidence(self):
        other, host = target([self.samples[i] for i in (0, 2, 3, 4)], self.status, 3)
        self.packet(other, host)
        for feed, opts in [(self.feed, self.host | dict(note=host["note"])), (other, self.host)]:
            with self.assertRaises(WireError):
                explain_review(feed, **opts)
        feed = copy.deepcopy(self.feed)
        feed["samples"][-1]["status"] = "supported"
        with self.assertRaises(WireError):
            explain_review(feed, **self.host)

    def test_freeze_note_before_reading_feed(self):
        host = copy.deepcopy(self.host)
        result = explain_review(self.feed, **self.host)

        def read():
            host["note"]["opening"].clear()
            host["note"]["seen"].clear()
            host["note"]["grant"] = "none"
            return self.feed

        self.assertEqual(_explain(read, **host), result)
