"""Conventional receiver replay and the model-facing ledger."""

import unittest
from pathlib import Path

from experiments.receiver.cases import cases
from experiments.receiver.reader import history, replay

_SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _AFTER = ((_SAMPLE / f"{name}.pwn").read_text() for name in ("before", "after"))
_BASE = """network 1 example
node dispatch ready
use unit as checked
wire 1 plan
source local exception
rule approve ready <- checked
rule alternate ready <- exception
rule hold !ready <- !checked
node unit checked
wire 1 review
source desk checked note
source lab checked
desk:1 + checked "private summary"
"""


class ReceiverReaderTest(unittest.TestCase):
    def test_each_history_is_distinct_and_replays_to_the_authored_status(self):
        texts = set()
        for row in cases():
            args = row["before"], row["after"], row["target"], row["unavailable"]
            with self.subTest(case=row["id"]):
                text = history(*args)
                self.assertNotIn(row["id"], text)
                self.assertNotIn(text, texts)
                texts.add(text)
                result = replay(*args)
                self.assertEqual(result["before"], "supported")
                self.assertEqual(result["after"], row["status"])
                self.assertEqual(result["current"], row["expected"] == "keep")
                self.assertEqual(bool(result["missing"]), row["expected"] == "request")
        self.assertEqual(len(texts), 60)

    def test_diamond_reaches_two_readers_and_preserves_an_unrelated_branch(self):
        for name, status, current in (
            ("build", "refuted", False),
            ("qa", "supported", False),
            ("release", "refuted", False),
            ("coordinator", "refuted", False),
            ("docs", "supported", True),
            ("support", "supported", True),
        ):
            expected = dict(before="supported", after=status, current=current, missing=[])
            self.assertEqual(replay(_BEFORE, _AFTER, name, []), expected)

    def test_missing_upstream_blocks_even_with_independent_evidence(self):
        absent = ["release", "support", "build"]
        for name, missing in (
            ("coordinator", ["build", "release"]),
            ("qa", ["build"]),
            ("support", ["support"]),
        ):
            self.assertEqual(
                replay(_BEFORE, _AFTER, name, absent),
                dict(before="supported", after=None, current=False, missing=missing),
            )
        self.assertTrue(replay(_BEFORE, _AFTER, "docs", absent)["current"])

    def test_ledger_groups_earlier_ids_and_new_events_without_evidence_text(self):
        later = _BASE + 'desk:2 - desk:1 "withdraw"\ndesk:3 + !checked "replacement"'
        self.assertEqual(
            history(_BASE, later, "dispatch", ["unit", "dispatch"]),
            """Target dispatch
Unavailable dispatch, unit
Node dispatch exports ready
checked = verdict of unit
ready <- checked
ready <- exception
!ready <- !checked
Earlier: none
Added: none
Node unit exports checked
Earlier: desk:1 + checked
Added: desk:2 - desk:1; desk:3 + !checked""",
        )
        text = history(_BEFORE, _AFTER, "coordinator", [])
        self.assertIn("Unavailable none", text)
        self.assertIn("package.ready <- verified & package.signed", text)
        self.assertIn("Added: editor:2 + typo", text)
        self.assertNotIn("Run 28", text)
        self.assertNotIn("different branch", text)

    def test_disagreement_blocks_both_signs_until_the_conflict_is_resolved(self):
        disputed = _BASE + 'lab:1 + !checked "Objection"\n'
        self.assertEqual(replay(_BASE, disputed, "unit", [])["after"], "conflict")
        self.assertEqual(replay(_BASE, disputed, "dispatch", [])["after"], "unknown")
        other = disputed + 'desk:2 - desk:1 "Clear previous vote"'
        self.assertEqual(replay(_BASE, other, "dispatch", [])["after"], "refuted")
        resolved = disputed + 'lab:2 - lab:1 "Incorrect objection"'
        self.assertTrue(replay(_BASE, resolved, "dispatch", [])["current"])

    def test_renewals_depend_on_live_ids_even_when_signs_are_unchanged(self):
        for added in (
            'desk:2 - desk:1 "Old"\ndesk:3 + checked "New"',
            'lab:1 + checked "Second writer"',
        ):
            result = replay(_BASE, _BASE + added, "dispatch", [])
            self.assertEqual(result["after"], "supported")
            self.assertFalse(result["current"])
        self.assertTrue(replay(_BASE, _BASE + 'desk:2 + note "Comment"', "dispatch", [])["current"])

    def test_blocked_rule_still_depends_on_its_second_premise(self):
        first = _BASE.replace("ready <- checked", "ready <- exception & checked").replace(
            "!ready <- !checked", "!ready <- !exception"
        )
        later = first + 'desk:2 - desk:1 "Withdraw"'
        self.assertEqual(
            replay(first, later, "dispatch", []),
            dict(before="unknown", after="unknown", current=False, missing=[]),
        )
        self.assertEqual(replay(first, later, "dispatch", ["unit"])["missing"], ["unit"])
