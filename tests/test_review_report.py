"""Only the checked row can supply the displayed event and text."""

import unittest
from itertools import permutations

from premisewire import WireError, canonical
from premisewire.review_report import parse_proposal, present_review


def change(**fields):
    return dict(kind="change", revision=3, fields=fields)


def row(cause):
    return dict(id="brief", attention="new", cause=cause)


PASSED = row(change(status=["refuted", "supported"]))
CLAIM = dict(event="passed", revision=3, now="unverified")


class ReviewReport(unittest.TestCase):
    def test_first_transition_is_historical_whatever_the_new_value(self):
        labels = {"supported": "passed", "refuted": "failed", "unknown": "unknown"}
        for before, after in permutations(labels, 2):
            report = present_review(row(change(status=[before, after])))
            self.assertEqual(
                report,
                dict(
                    id="brief",
                    claim=dict(event=labels[after], revision=3, now="unverified"),
                    text=(
                        f"At revision 3, the build verdict changed from {before} to {after}. "
                        "The current build needs a separate check."
                    ),
                    comparison="absent",
                ),
            )

    def test_only_selected_changes_appear_in_text(self):
        for pair, event, phrase in (
            ([False, True], "renewed", "matched again"),
            ([True, False], "expired", "stopped matching"),
        ):
            receipt = present_review(row(change(receipt_current=pair)))
            self.assertEqual(receipt["claim"], dict(CLAIM, event=event))
            self.assertIn(phrase, receipt["text"])
            self.assertNotIn("verdict", receipt["text"])
            status = ["refuted", "supported"]
            both = present_review(row(change(receipt_current=pair, status=status)))
            self.assertEqual(both, present_review(row(change(status=status, receipt_current=pair))))
            self.assertEqual(both["claim"], dict(CLAIM, event="changed"))
            self.assertIn(phrase, both["text"])
            self.assertIn("refuted to supported", both["text"])

    def test_gaps_and_undated_events_never_imply_a_verdict(self):
        for event in ("lost", "restored", "access", "withheld", "open", "clear"):
            if event in ("lost", "restored"):
                revision = 2 if event == "lost" else 256
                source = row(dict(kind=event, revision=revision))
            else:
                revision = None
                source = (
                    row(dict(kind=event))
                    if event in ("access", "withheld")
                    else dict(id="brief", attention=event, cause=None)
                )
            expected = dict(event=event, revision=revision, now="unverified")
            report = present_review(source, proposal=canonical(expected))
            self.assertEqual(report["comparison"], "matched")
            self.assertEqual(report["claim"], expected)
            self.assertNotRegex(report["text"], "supported|refuted|receipt")
            self.assertEqual("revision" in report["text"], revision is not None)

    def test_proposal_is_structural_and_has_a_byte_limit(self):
        message = b' { "revision": 3, "now": "unverified", "event": "passed" }\n'
        for data in (message, message.decode(), message.ljust(512)):
            self.assertEqual(parse_proposal(data), CLAIM)
            self.assertEqual(present_review(PASSED, proposal=data)["comparison"], "matched")
        self.assertEqual(
            present_review(PASSED, proposal=message.ljust(513))["comparison"], "invalid"
        )

    def test_a_mistaken_claim_or_abstention_never_changes_the_display(self):
        for change in (
            dict(revision=1),
            dict(revision=None),
            dict(revision=256),
            dict(event="failed"),
            dict(event="open"),
            dict(event="unsure"),
            dict(now="pass"),
            dict(now="fail"),
        ):
            candidate = dict(CLAIM, **change)
            message = canonical(candidate)
            self.assertEqual(parse_proposal(message), candidate)
            result = present_review(PASSED, proposal=message)
            self.assertEqual(result, dict(present_review(PASSED), comparison="mismatch"))

    def test_invalid_json_or_bad_domains_never_echo_the_candidate(self):
        for data in (
            CLAIM,
            [],
            b"\xff",
            "\ud800",
            "null",
            "{}",
            "[]",
            "not a report",
            '{"event":"failed","event":"passed","revision":3,"now":"unverified"}',
            canonical(dict(CLAIM, extra="private")),
            canonical(dict(CLAIM, event=["passed"])),
            canonical(dict(CLAIM, now="supported")),
            canonical(dict(CLAIM, event="omit")),
            *(canonical(dict(CLAIM, revision=r)) for r in (True, 0, -1, 257, "3", 3.0)),
        ):
            with self.assertRaises(WireError):
                parse_proposal(data)
            self.assertEqual(
                present_review(PASSED, proposal=data),
                dict(present_review(PASSED), comparison="invalid"),
            )

    def test_only_closed_tool_rows_and_consistent_causes(self):
        for data in (
            {},
            None,
            [],
            dict(PASSED, id="bad id"),
            dict(PASSED, attention="other"),
            dict(PASSED, ticket="private"),
            dict(PASSED, attention="clear"),
            dict(PASSED, attention="open"),
            row(None),
            row({}),
            row(dict(kind=[])),
            row(dict(kind="access", revision=2)),
            row(dict(kind="withheld", fields={})),
            row(dict(kind="lost", revision=2, fields={})),
            row(dict(kind="restored")),
            row(dict(kind="unexpected", revision=2)),
            row(change()),
            row(change(other=[0, 1])),
            row(change(status=["unknown", "unknown"])),
            row(change(status=["supported", "fail"])),
            row(change(status=["unknown"])),
            row(change(status=[{}, "unknown"])),
            row(change(receipt_current=[False, 1])),
            row(change(receipt_current=[True, True])),
            row(change(receipt_current=(True, False))),
            *(row(dict(kind="lost", revision=r)) for r in (True, 1, 257, 2.0, "2", None)),
        ):
            with self.assertRaises(WireError):
                present_review(data, proposal=canonical(CLAIM))
