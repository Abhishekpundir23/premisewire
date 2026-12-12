"""Independent controls for predictions, withdrawal references and rule semantics."""

import unittest
from itertools import product
from unittest.mock import patch

from experiments.transfer.checkers import conventional, replay
from premisewire import load_packet, parse

_POLICY, _ = parse("""wire 1 test
source left a b
source right a b
source hold c
rule accept done <- middle & !c
rule deny !done <- !middle
rule alternative done <- c
rule positive middle <- a
rule negative !middle <- b
""")


def _row(rid, atom="a", ref=None):
    return {"id": rid, "atom": atom, "text": "Report " + rid, "ref": ref}


class TransferCheckersTest(unittest.TestCase):
    def check_both(self, reports, labels, expected, goal="a"):
        for checker in (conventional, replay):
            with self.subTest(checker=checker.__name__, labels=labels, goal=goal):
                self.assertEqual(checker(_POLICY, reports, labels, goal), expected)

    def test_earlier_target_after_skipped_report_and_duplicate_support(self):
        rows = [
            _row("left:1"),
            _row("left:2"),
            _row("left:3"),
            _row("left:4", ref="left:2"),
        ]
        self.check_both(rows, ["unclear", "no", "yes", "withdraw"], "supported")
        self.check_both(rows, ["unclear", "no", "no", "withdraw"], "refuted")
        self.check_both(rows, ["unclear", "no", "yes", "unclear"], "conflict")
        self.check_both(rows, ["unclear", "no", "yes", "yes"], "conflict")

    def test_withdrawal_requires_active_same_owner_same_atom_reference(self):
        rows = [_row("left:1"), _row("right:1"), _row("left:2", "b")]
        for ref in (None, "left:4", "right:1", "left:2", "left:3"):
            self.check_both(
                [*rows, _row("left:3", ref=ref)], ["yes", "yes", "yes", "withdraw"], "invalid"
            )
        first = [_row("left:1"), _row("left:2", ref="left:1")]
        for ref in ("left:1", "left:2"):
            self.check_both(
                [*first, _row("left:3", ref=ref)], ["yes", "withdraw", "withdraw"], "invalid"
            )

    def test_abstention_is_distinct_from_unclear_and_invalid(self):
        rows = [_row("left:1"), _row("left:2", ref="left:1")]
        self.check_both(rows, ["yes", "abstain"], "abstain")
        self.check_both(rows, ["unclear", "unclear"], "unknown")
        self.check_both(rows, ["unclear", "yes"], "supported")
        for labels in (
            ["unclear", "withdraw"],
            ["abstain", "withdraw"],
            ["withdraw", "abstain"],
            ["abstain", "broken"],
            ["yes"],
            ["yes", "yes", "yes"],
        ):
            self.check_both(rows, labels, "invalid")

    def test_writer_permissions_and_original_report_sequence(self):
        for bad in (_row("left:2"), _row("other:1"), _row("left:1", "c")):
            self.check_both([bad], ["yes"], "invalid")
        self.check_both([_row("left:1")] * 2, ["yes", "no"], "invalid")
        self.check_both([_row("left:1")], ["yes"], "invalid", goal="!a")

    def test_recursion_against_independent_truth_table(self):
        rows = [_row("left:1"), _row("right:1"), _row("left:2", "b"), _row("hold:1", "c")]
        for votes in product(("yes", "no", "unclear"), repeat=4):
            a = set(votes[:2]) - {"unclear"} == {"yes"}
            b = votes[2] == "yes"
            c = votes[3]
            accept = c == "yes" or (a and not b and c == "no")
            deny = b and not a
            expected = {
                (False, False): "unknown",
                (True, False): "supported",
                (False, True): "refuted",
                (True, True): "conflict",
            }
            self.check_both(rows, list(votes), expected[accept, deny], "done")

    def test_only_replay_transports_writer_scoped_binary_evidence(self):
        rows = [_row("left:1"), _row("right:1"), _row("left:2", ref="left:1")]
        labels = ["yes", "no", "withdraw"]
        with patch("experiments.transfer.checkers.load_packet", wraps=load_packet) as receiver:
            self.assertEqual(conventional(_POLICY, rows, labels, "a"), "refuted")
            receiver.assert_not_called()
            self.assertEqual(replay(_POLICY, rows, labels, "a"), "refuted")
            self.assertEqual(receiver.call_count, 2)
            for call, writer in zip(receiver.call_args_list, ("left", "right"), strict=True):
                self.assertTrue(call.args[2].startswith(b"PWB1"))
                self.assertEqual(call.kwargs["writers"], [writer])
