"""Keep an earlier selected statement distinct from permission to make a new one."""

import copy
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import WireError, canonical
from premisewire.clarify import clarification_reply
from premisewire.observer import MAX_SAMPLES, RunObserver, build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.protocol import MAX_PACKET
from premisewire.recheck import assess_review
from premisewire.tracked import TrackedTurnStore

CASES = {row["id"]: row for row in demo_plan()["cases"]}
CASE = "parcel"
FIELDS = ("status", "receipt", "both")


def triple(n):
    first = CASES[f"run-{n:02}-1"]
    return first["before"], first["after"], CASES[f"run-{n:02}-2"]["after"]


def feed(*samples):
    return build_feed(case_id=CASE, samples=list(samples))


def head(packet):
    samples = packet["samples"]
    return dict(
        case=CASE,
        revision=len(samples),
        fingerprint=samples[-1] and samples[-1]["fingerprint"],
        digest=packet["digest"],
    )


def options(packet, opening, select="both"):
    return dict(
        case_id=CASE,
        expected=packet["digest"],
        baseline=packet["samples"][0]["fingerprint"],
        opening=opening,
        select=select,
        grant="both",
        confirmed=select,
    )


RETAIN = dict(action="retain", reason="unchanged", changed=[])


def change(*fields):
    return dict(action="ask", reason="changed", changed=list(fields))


class ReviewContinuity(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = triple(2)
        self.packet = feed(self.a, self.b, self.c)
        self.opening = head(feed(self.a, self.b))
        self.opts = options(self.packet, self.opening)

    def test_passing_rerun_only_invalidates_the_citation(self):
        for select in FIELDS:
            expected = RETAIN if select == "status" else change("receipt_current")
            for value in [
                self.packet,
                canonical(self.packet),
                canonical(self.packet).encode() + b"\n",
            ]:
                self.assertEqual(
                    assess_review(value, **options(self.packet, self.opening, select)), expected
                )

    def test_two_unchanged_endpoints_can_hide_a_failure(self):
        a, b, c = triple(8)
        self.assertEqual([d["status"] for d in (a, b, c)], ["supported", "refuted", "supported"])
        packet = feed(a, b, c)
        self.assertEqual(
            assess_review(packet, **options(packet, head(feed(a)), "status")), change("status")
        )
        self.assertEqual(
            assess_review(packet, **options(packet, head(feed(a)))),
            change("receipt_current", "status"),
        )

    def test_receipt_baseline_does_not_move_with_note_or_next_rerun(self):
        a, b, c = triple(8)
        self.assertEqual(len({canonical(d["receipt"]) for d in (a, b, c)}), 3)
        start = head(feed(a, b))
        packet = feed(a, b, c)
        self.assertEqual(assess_review(packet, **options(packet, start, "receipt")), RETAIN)
        self.assertEqual(assess_review(packet, **options(packet, start)), change("status"))

    def test_same_opening_with_another_receipt_can_need_a_different_decision(self):
        a, b, c = triple(8)
        packet = feed(a, b, c)
        host = options(packet, head(feed(a, b)), "receipt")
        self.assertEqual(assess_review(packet, **host), RETAIN)
        host["baseline"] = b["fingerprint"]
        self.assertEqual(assess_review(packet, **host), change("receipt_current"))
        for pin in [c["fingerprint"], "a" * 64]:
            with self.assertRaisesRegex(WireError, "baseline"):
                assess_review(packet, **(host | dict(baseline=pin)))

    def test_opening_at_target_and_outage_before_opening(self):
        packet = feed(self.a, None, self.a, self.b)
        prior = head(feed(self.a, None, self.a))
        for opening in [prior, head(packet)]:
            self.assertEqual(assess_review(packet, **options(packet, opening)), RETAIN)

    def test_outage_masks_changes_and_requires_review_even_on_restoration(self):
        a, b, c = triple(8)
        for samples, action, reason in [
            ([a, b, None], "wait", "unavailable"),
            ([a, None, a], "ask", "interrupted"),
            ([a, None, b, c], "ask", "interrupted"),
            ([a, None, b, None], "wait", "unavailable"),
        ]:
            packet = feed(*samples)
            for select in FIELDS:
                self.assertEqual(
                    assess_review(packet, **options(packet, head(feed(a)), select)),
                    dict(action=action, reason=reason, changed=[]),
                )

    def test_host_gate_precedes_load_and_never_silently_narrows(self):
        for select, grant, confirmed in product(FIELDS, (*FIELDS, "none"), (*FIELDS, None)):
            args = self.opts | dict(select=select, grant=grant, confirmed=confirmed)
            if grant not in ("both", select):
                expected = "deny", "denied"
            elif confirmed is None:
                expected = "ask", "unconfirmed"
            elif confirmed != select:
                expected = "ask", "mismatch"
            else:
                continue
            with (
                self.subTest(select=select, grant=grant, confirmed=confirmed),
                patch("premisewire.recheck._checked") as read,
            ):
                outcome = assess_review(b"no evidence", **args)
                read.assert_not_called()
                self.assertEqual(outcome, dict(action=expected[0], reason=expected[1], changed=[]))
        self.assertEqual(
            assess_review(
                self.packet,
                **(self.opts | dict(select="status", confirmed="status", grant="status")),
            ),
            RETAIN,
        )

    def test_host_metadata_validation_precedes_permission_decision(self):
        bad = [
            dict(expected="a"),
            dict(baseline=True),
            dict(case_id="Wrong"),
            dict(confirmed=False),
            dict(select="clarify"),
            dict(grant="all"),
            dict(opening=None),
            dict(opening=self.opening | dict(extra=1)),
        ]
        for k, v in [
            ("revision", True),
            ("revision", 0),
            ("revision", 1.0),
            ("revision", MAX_SAMPLES + 1),
            ("case", "other"),
            ("fingerprint", None),
            ("digest", "ABC"),
        ]:
            bad.append(dict(opening=self.opening | {k: v}))
        for override in bad:
            with self.subTest(override=override), self.assertRaises(WireError):
                assess_review(self.packet, **(self.opts | dict(grant="none") | override))

    def test_matching_last_fingerprint_does_not_hide_an_earlier_fork(self):
        a, b, c = triple(8)
        original = head(feed(a, b, c))
        branch = feed(a, None, c)
        self.assertEqual(original["fingerprint"], head(branch)["fingerprint"])
        with self.assertRaisesRegex(WireError, "prefix"):
            assess_review(branch, **options(branch, original))

    def test_inconsistent_authorization_or_opening_rejected(self):
        for alteration in [
            dict(expected="0" * 64),
            dict(opening=head(self.packet) | dict(revision=4)),
            dict(opening=self.opening | dict(fingerprint=self.c["fingerprint"])),
            dict(opening=self.opening | dict(digest="1" * 64)),
        ]:
            with self.assertRaises(WireError):
                assess_review(self.packet, **(self.opts | alteration))
        older = feed(self.a)
        with self.assertRaisesRegex(WireError, "prefix"):
            assess_review(older, **options(older, self.opening))

    def test_entire_feed_is_checked_even_for_one_field_or_a_later_outage(self):
        for index in range(3):
            altered = feed(self.a, self.b, self.c, None)
            altered["samples"][index]["receipt"]["facts"].clear()
            with self.assertRaises(WireError):
                assess_review(altered, **options(altered, self.opening, "status"))
        raw = canonical(self.packet)
        for wire in [
            raw + "\n\n",
            " " + raw,
            '{"case":"parcel",' + raw[1:],
            b"\xff",
            b" " * (MAX_PACKET + 1),
        ]:
            with self.assertRaises(WireError):
                assess_review(wire, **self.opts)

    def test_assessments_are_independent_and_do_not_retain_caller_objects(self):
        original = copy.deepcopy((self.opts, self.packet))
        assessment = assess_review(self.packet, **self.opts)
        assessment["changed"].clear()
        self.assertEqual((self.opts, self.packet), original)
        self.assertEqual(assess_review(self.packet, **self.opts), change("receipt_current"))

    def test_retained_note_does_not_reopen_a_consumed_turn(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "desk.db"
            desk = TrackedTurnStore.create(path, clock=lambda: 100)
            observer = RunObserver(path)
            opening = feed(self.a, self.b)
            observer.apply(opening, case_id=CASE, expected=opening["digest"])
            saved = observer.head(case_id=CASE)
            turn = dict(session="desk", turn="first")
            q = desk.issue(
                **turn,
                case_id=CASE,
                revision=2,
                anchor="status",
                mode="direct",
                grant="status",
                baseline=self.a["fingerprint"],
                observed=self.b["fingerprint"],
                expires_at=200,
            )
            wire = clarification_reply(q, "status")
            first = desk.finish(
                wire,
                **turn,
                confirmed="status",
                load=lambda: (self.a, self.b),
                latest=lambda: self.b["fingerprint"],
            )
            self.assertEqual(first, dict(outcome="answered", answer=dict(status="supported")))
            observer.apply(self.packet, case_id=CASE, expected=self.packet["digest"])
            before = desk.status(**turn)
            db_bytes = path.read_bytes()
            self.assertEqual(
                assess_review(self.packet, **options(self.packet, saved, "status")), RETAIN
            )
            self.assertEqual(path.read_bytes(), db_bytes)
            self.assertEqual(desk.status(**turn), before)
            self.assertEqual(
                (before["state"], before["revision"], before["published_revision"]),
                ("answered", 2, 3),
            )
            with self.assertRaisesRegex(WireError, "consumed"):
                desk.finish(wire, **turn, confirmed="status", load=self.fail, latest=self.fail)
