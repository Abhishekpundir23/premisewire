"""Behavior of change reports at the snapshot, evidence and path boundaries."""

import copy
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO
from math import comb, factorial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import WireError, canonical, digest, parse, receipt, trace_changes, verify_changes
from premisewire.cli import main

POLICY = """wire 1 session
source a x y z
source b x y
source c misc
rule path ready <- x & y
rule other ready <- z
rule opposite !ready <- !x
rule downstream go <- ready
"""
OPEN = """a:1 + x "Confirmed."
a:2 + y "Supplied."
"""
CLOSED = (
    OPEN
    + """b:1 + !x "Dispute."
b:2 - b:1 "Correction."
"""
)


def snapshot(extra=""):
    return parse(POLICY + extra)


class ChangesTest(unittest.TestCase):
    def test_identical_receipts_hide_two_changes(self):
        old, new = snapshot(OPEN), snapshot(CLOSED)
        self.assertEqual(receipt(*old, "ready"), receipt(*new, "ready"))
        result = trace_changes(old, new, "ready", order=["b:1", "b:2"])
        self.assertEqual(result["before_snapshot"], digest(*old))
        self.assertEqual(result["after_snapshot"], digest(*new))
        self.assertFalse(result["evidence_changed"])
        self.assertEqual(
            result["steps"],
            [
                dict(event="b:1", change="verdict", status="unknown"),
                dict(event="b:2", change="verdict", status="supported"),
            ],
        )
        self.assertEqual(
            result["findings"]["returned"],
            {
                "result": "always",
                "yes": ["b:1", "b:2"],
                "no": None,
                "count": "1",
            },
        )
        self.assertEqual(result["findings"]["conflict"]["result"], "never")
        self.assertEqual(trace_changes(old, new, "x")["findings"]["conflict"]["result"], "always")

    def test_other_proofs_and_repeated_assertions_change_only_evidence(self):
        old = snapshot(OPEN)
        new = snapshot(
            OPEN
            + """a:3 + z "Backup."
b:1 + y "Second writer."
a:4 - a:2 "Old report retired."
a:5 - a:1 "Old report retired."
c:1 + misc "Private."
c:2 - c:1 "Expired."
"""
        )
        report = trace_changes(old, new, "go", order=[e.id for e in new[1][2:]])
        self.assertEqual([s["change"] for s in report["steps"]], ["evidence"] * 4 + ["none"] * 2)
        self.assertTrue(report["evidence_changed"])
        self.assertEqual(report["findings"]["changed"]["count"], "0")
        self.assertNotIn("Private", canonical(report))
        self.assertNotIn("Backup", canonical(report))

    def test_enter_and_leave_evidence_without_changing_the_goal(self):
        end = snapshot('a:1 + y "Only one premise."\na:2 - a:1 "Canceled."')
        r = trace_changes(snapshot(), end, "ready")
        self.assertEqual(r["findings"]["evidence_only"]["yes"], ["a:1", "a:2"])
        self.assertEqual(r["findings"]["changed"]["result"], "never")
        self.assertFalse(r["evidence_changed"])

    def test_distinct_changes_do_not_mean_a_return(self):
        end = snapshot('a:1 + x "Yes."\nb:1 + !x "No."')
        r = trace_changes(snapshot(), end, "x")
        self.assertEqual(r["orders"], "2")
        self.assertEqual(r["findings"]["conflict"]["result"], "always")
        self.assertEqual(r["findings"]["returned"]["result"], "never")
        self.assertEqual(r["findings"]["changed"]["yes"], ["a:1", "b:1"])

    def test_return_to_intermediate_state_and_unknown_count(self):
        end = snapshot('a:1 + x "Yes."\nb:1 + !x "No."\nb:2 - b:1 "Withdraw."')
        r = trace_changes(snapshot(), end, "x")
        self.assertEqual(r["findings"]["returned"]["count"], "2")
        self.assertEqual(r["findings"]["returned"]["no"], ["b:1", "a:1", "b:2"])
        self.assertEqual(r["findings"]["conflict"]["no"], ["b:1", "b:2", "a:1"])
        self.assertEqual(r["findings"]["conflict"]["count"], "2")

    def test_disjoint_writer_additions_have_no_effect(self):
        end = snapshot(OPEN + 'c:1 + misc "Unrelated."')
        report = trace_changes(snapshot(OPEN), end, "ready")
        self.assertFalse(report["evidence_changed"])
        self.assertEqual({f["result"] for f in report["findings"].values()}, {"never"})

    def test_retractions_of_baseline_and_new_messages_are_distinct(self):
        base = snapshot(OPEN)
        after = snapshot(
            OPEN
            + """a:3 - a:1 "Correction."
a:4 + x "Confirmed."
a:5 - a:4 "Again."
a:6 + x "Confirmed."
"""
        )
        r = trace_changes(base, after, "ready")
        self.assertTrue(r["evidence_changed"])
        self.assertEqual(r["before"], r["after"])
        self.assertEqual(r["findings"]["returned"]["result"], "always")
        self.assertEqual(r["findings"]["evidence_only"]["result"], "never")

    def test_saved_conflict_and_empty_interval(self):
        policy, events = snapshot(OPEN + 'b:1 + !x "Dispute."')
        stream = iter(events)
        for order in (None, []):
            history = (policy, stream if order is None else events)
            report = trace_changes(history, history, "x", order=order)
            self.assertEqual(report["before"], "conflict")
            self.assertEqual(report["steps"], order)
            self.assertEqual((report["events"], report["positions"], report["orders"]), (0, 1, "1"))
            self.assertEqual(
                report["findings"]["conflict"],
                {"count": "1", "result": "always", "yes": [], "no": None},
            )
            self.assertEqual(report["findings"]["changed"]["no"], [])

    def test_prefix_is_per_writer_and_report_independent_of_file_order(self):
        end = snapshot(CLOSED)
        policy, events = end
        shuffled = replace(policy, rules=tuple(reversed(policy.rules))), events[2:] + events[:2]
        old = snapshot(OPEN)
        self.assertEqual(trace_changes(old, end, "ready"), trace_changes(old, shuffled, "ready"))
        r = trace_changes(snapshot(), end, "ready")
        self.assertEqual(r, trace_changes(snapshot(), shuffled, "ready"))
        self.assertEqual(r["orders"], "6")
        self.assertEqual(r["positions"], 9)
        self.assertIsNone(r["steps"])

    def test_reports_pin_every_input_including_unrelated_history_and_order(self):
        before = snapshot()
        end = snapshot(CLOSED)
        order = ["a:1", "a:2", "b:1", "b:2"]
        report = trace_changes(before, end, "ready", order=order)
        baseline = copy.deepcopy(report)
        checked = verify_changes(before, end, "ready", report, order=order)
        self.assertEqual(checked, report)
        self.assertIsNot(checked, report)
        for a, b, goal, seq in [
            (before, end, "ready", None),
            (before, end, "go", order),
            (before, end, "ready", ["a:1", "b:1", "b:2", "a:2"]),
            (before, snapshot(CLOSED.replace("Dispute", "Doubt")), "ready", order),
            (snapshot(OPEN), end, "ready", order[2:]),
        ]:
            with self.assertRaises(WireError):
                verify_changes(a, b, goal, report, order=seq)
        other = snapshot(CLOSED + 'c:1 + misc "First."')
        altered = snapshot(CLOSED + 'c:1 + misc "Other."')
        with self.assertRaises(WireError):
            verify_changes(before, altered, "ready", trace_changes(before, other, "ready"))
        self.assertEqual(report, baseline)

    def test_forged_report_shapes_counts_and_witnesses(self):
        old, new = snapshot(), snapshot('a:1 + x "Confirmed."')
        report = trace_changes(old, new, "x")
        for altered in [
            None,
            {},
            [],
            dict(report, extra=None),
            dict(report, orders=1),
            dict(report, events=True),
            dict(report, evidence_changed=1),
            dict(report, positions=2.0),
            dict(report, mode="ordered"),
        ]:
            with self.assertRaises(WireError):
                verify_changes(old, new, "x", altered)
        for k, v in [
            ("result", "never"),
            ("count", "01"),
            ("yes", ("a:1",)),
            ("yes", []),
            ("no", ["a:1"]),
        ]:
            bad = copy.deepcopy(report)
            bad["findings"]["changed"][k] = v
            with self.assertRaises(WireError):
                verify_changes(old, new, "x", bad)

    def test_incomplete_reordered_and_malformed_logs(self):
        old, new = snapshot(OPEN), snapshot(CLOSED)
        for order in (
            [],
            {},
            "b:1",
            ["b:2", "b:1"],
            ["b:1", "b:1"],
            ["a:2", "b:1"],
            ["b:1", "b:3"],
            ["b:1", None],
            ["b:1", {}],
            ["b:1", True],
            ["b:1"],
        ):
            with self.subTest(order=order), self.assertRaises(WireError):
                trace_changes(old, new, "ready", order=order)
        with self.assertRaises(WireError):
            trace_changes(snapshot(), new, "ready", order=["a:2", "a:1", "b:1", "b:2"])

    def test_invalid_snapshots_goals_and_history_forks(self):
        old, new = snapshot(OPEN), snapshot(CLOSED)
        for invalid in [None, ("x", ()), (old[0], {}), (old[0], "text"), ([],), list(old)]:
            with self.assertRaises(WireError):
                trace_changes(invalid, new, "ready")
        for a, b in [
            (new, old),
            (snapshot(OPEN.replace("Confirmed", "Changed")), new),
            (old, (new[0], new[1][1:])),
            (old, (replace(new[0], name="other"), new[1])),
            (snapshot(), parse(POLICY.replace("x & y", "x"))),
            (snapshot(), parse(POLICY.replace("session", "other"))),
        ]:
            with self.assertRaises(WireError):
                trace_changes(a, b, "ready")
        for goal in ("missing", "!x", "", None, []):
            with self.assertRaises(WireError):
                trace_changes(old, new, goal)

    def test_positions_budget_and_large_exact_counts(self):
        names = [f"n{i}" for i in range(13)]
        source = "wire 1 many\n" + "".join(f"source {name} x\n" for name in names)
        lines = [f'{name}:1 + x "yes"\n' for name in names]
        old = parse(source)
        within = parse(source + "".join(lines[:-1]))
        result = trace_changes(old, within, "x")
        self.assertEqual(result["orders"], str(factorial(12)))
        self.assertEqual(result["positions"], 4096)
        self.assertEqual(
            result["findings"]["changed"]["yes"], [f"{w}:1" for w in sorted(names[:-1])]
        )
        end = parse(source + "".join(lines))
        with self.assertRaisesRegex(WireError, "4096"):
            trace_changes(old, end, "x")
        self.assertEqual(trace_changes(old, end, "x", order=[e.id for e in end[1]])["orders"], "1")
        even = snapshot("".join(f'{a}:{i} + x "a"\n' for a in "ab" for i in range(1, 33)))
        r = trace_changes(snapshot(), even, "x")
        self.assertEqual(r["orders"], str(comb(64, 32)))
        self.assertEqual(r["findings"]["evidence_only"]["count"], r["orders"])

    def test_full_ordered_protocol_limit_and_suffix_limit(self):
        events = "".join(f'a:{i} + x "Confirmed."\n' for i in range(1, 2049))
        end = snapshot(events)
        with self.assertRaisesRegex(WireError, "64 events"):
            trace_changes((end[0], end[1][:1983]), end, "x")
        self.assertEqual(trace_changes((end[0], end[1][:1984]), end, "x")["positions"], 65)
        r = trace_changes(snapshot(), end, "x", order=[e.id for e in end[1]])
        self.assertEqual(r["positions"], 2049)
        self.assertEqual(r["steps"][-1]["change"], "evidence")


class ChangesCommandTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = [
            self.write("before", POLICY + OPEN),
            self.write("after", POLICY + CLOSED),
            "x",
        ]
        self.order = self.write("order", '["b:1","b:2"]')

    def write(self, name, text):
        path = self.root / name
        path.write_text(text)
        return str(path)

    def invoke(self, args, data="", code=0):
        out, err = StringIO(), StringIO()
        with patch("sys.stdin") as source, redirect_stdout(out), redirect_stderr(err):
            source.buffer = BytesIO(data.encode())
            actual = main(args)
        self.assertEqual(actual, code, err.getvalue())
        if code:
            self.assertEqual(out.getvalue(), "")
            self.assertIn("premisewire:", err.getvalue())
        else:
            self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_cli_round_trip_and_stdin(self):
        for options in ([], ["--order", self.order]):
            wire = self.invoke(["changes", *self.files, *options])
            self.assertEqual(wire, canonical(json.loads(wire)) + "\n")
            checked = self.invoke(["verify-changes", *self.files, "-", *options], wire)
            self.assertEqual(wire, checked)
            self.invoke(
                ["verify-changes", *self.files, "-", *options],
                wire.replace('"orders":"1"', '"orders":"2"'),
                2,
            )
        self.invoke(["verify-changes", *self.files, "-"], wire, 2)
        self.assertEqual(
            self.invoke(["changes", *self.files, "--order", "-"], Path(self.order).read_text()),
            wire,
        )

    def test_reject_duplicate_keys_null_order_and_reused_stdin(self):
        self.invoke(["verify-changes", *self.files, "-"], '{"goal":"x","goal":"x"}', 2)
        for invalid in ("null", "{}", "true", "not-json", '["b:1", "b:1"]'):
            self.invoke(["changes", *self.files, "--order", "-"], invalid, 2)
        self.invoke(["changes", "-", "-", "x"], code=2)
        self.invoke(["verify-changes", *self.files, "-", "--order", "-"], code=2)
