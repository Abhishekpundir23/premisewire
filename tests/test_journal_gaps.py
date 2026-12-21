"""Exact completion sets, binding to the supplied history and bounded work."""

import unittest
from dataclasses import replace

from experiments.journal_comparison.cases import cases
from premisewire import (
    Journal,
    WireError,
    analyze_gaps,
    canonical,
    compare_journals,
    parse,
    render_gap_analysis,
    verify_gap_analysis,
)
from premisewire.journal_gaps import MAX_GAP_ANALYSIS


def pins(left, right):
    return dict(left_target=left.pin, right_target=right.pin)


def analyze(left, right, goal="ok"):
    return analyze_gaps(left, right, goal, **pins(left, right))


def history(source, *saves):
    policy, events = parse(source)
    groups = []
    start = 0
    for length in saves:
        stop = start + abs(length)
        ids = [event.id for event in events[start:stop]]
        groups.append(dict(kind="gap" if length < 0 else "commit", events=ids))
        start = stop
    return Journal(policy, "desk", events, boundaries=groups)


def repeats(count):
    return "wire 1 checks\nsource a ok\n" + "".join(
        f'a:{i} + ok "Test {i}."\n' for i in range(1, count + 1)
    )


class GapAnalysisTests(unittest.TestCase):
    def test_original_is_preserved_even_when_an_inference_becomes_definite(self):
        for c in cases():
            with self.subTest(case=c.name):
                a, b = c.left, c.right
                report = analyze(a, b, c.goal)
                original = compare_journals(a, b, c.goal, **pins(a, b))
                self.assertEqual(report["observed"], original)
                for key in ("evidence", "verdict"):
                    if original[key]["result"] != "uncertain":
                        self.assertEqual(report[key]["result"], original[key]["result"])
                    if not original["left"]["gaps"] and not original["right"]["gaps"]:
                        self.assertEqual(report[key]["left"], 1)
                        self.assertEqual(report[key]["right"], 1)

    def test_empty_histories_are_one_identical_possibility(self):
        empty = history(repeats(0))
        result = analyze(empty, empty)
        self.assertEqual(result["schedules"], dict(left=1, right=1))
        for axis in ("verdict", "evidence"):
            self.assertEqual(result[axis], dict(left=1, right=1, shared=1, result="same"))

    def test_no_assumption_of_shared_hidden_choices_even_for_identical_pins(self):
        desk = history(repeats(1) + 'a:2 - a:1 "Withdraw."\n', -2)
        report = analyze(desk, desk)
        self.assertEqual(report["schedules"], dict(left=2, right=2))
        for key in ("verdict", "evidence"):
            self.assertEqual(report[key], dict(left=2, right=2, shared=2, result="uncertain"))
            self.assertIsNone(report["observed"][key]["first"])

    def test_mixed_gap_both_signs_and_an_inactive_rule_path(self):
        source = """wire 1 checks
source a closed noise
source b signed
rule admit ok <- !closed & signed
rule reject !ok <- closed
a:1 + !closed "Clear."
a:2 + noise "Internal."
b:1 + signed "Approved."
a:3 - a:2 "Clear noise."
a:4 + closed "Dispute."
"""
        gap, atomic = history(source, -4, 1), history(source, 4, 1)
        r = analyze(gap, atomic)
        self.assertEqual(r["schedules"], dict(left=3, right=1))
        self.assertEqual(r["evidence"], dict(left=3, right=1, shared=1, result="uncertain"))
        self.assertEqual(r["verdict"], dict(left=1, right=1, shared=1, result="same"))
        self.assertEqual(r["observed"]["left"]["after"], "unknown")
        # The first two writers can also deliver the opposing sign before approval.
        all_at_once = history(source, -5)
        r = analyze(all_at_once, atomic)
        self.assertEqual(r["schedules"]["left"], 8)
        self.assertEqual(r["verdict"], dict(left=2, right=1, shared=1, result="uncertain"))

    def test_irrelevant_gap_cannot_erase_a_recorded_reversal(self):
        source = """wire 1 checks
source a ok note
a:1 + ok "First."
a:2 + !ok "Dispute."
a:3 - a:2 "Withdraw."
a:4 + note "Background."
"""
        a, b = history(source, 1, 1, 1, -1), history(source, 1, 2, 1)
        r = analyze(a, b)
        for axis in ("verdict", "evidence"):
            self.assertEqual(r["observed"][axis]["result"], "uncertain")
            self.assertEqual(r["observed"][axis]["first"]["index"], 2)
            self.assertEqual(r[axis], dict(left=1, right=1, shared=0, result="different"))

    def test_distinct_edits_to_retired_evidence_remain_distinct(self):
        events = repeats(1) + 'a:2 - a:1 "No longer needed."\n'
        a = history(events, -1, 1)
        b = history(events.replace("Test 1", "Épreuve 1"), 1, 1)
        changed = analyze(a, b)
        self.assertEqual(changed["evidence"]["result"], "different")
        self.assertEqual(changed["verdict"]["result"], "same")
        self.assertNotIn("Épreuve", canonical(changed))
        altered_withdrawal = history(events.replace("No longer needed", "Retired"), 1, 1)
        self.assertEqual(analyze(a, altered_withdrawal)["evidence"]["result"], "same")

    def test_limit_counts_schedules_before_deduplication_and_across_gaps(self):
        ten = repeats(10)
        same = history(ten, 10)
        at_limit = history(ten, -6, -4)
        r = analyze(same, at_limit)
        self.assertEqual(r["schedules"], dict(left=1, right=256))
        self.assertEqual(r["verdict"], dict(left=1, right=1, shared=1, result="same"))
        self.assertEqual(r["evidence"], dict(left=1, right=256, shared=0, result="different"))
        a = history(repeats(11), -6, -5)
        r = analyze(a, same)
        self.assertEqual(r["schedules"], dict(left=None, right=1))
        self.assertEqual(r["verdict"], dict(left=None, right=None, shared=None, result="uncertain"))
        self.assertEqual(r["evidence"]["result"], "different")
        packet = canonical(r).encode()
        text = render_gap_analysis(packet, a, same, "ok", **pins(a, same))
        self.assertIn("Schedule limit exceeded", text)
        self.assertNotIn("permitted pair", text)

    def test_large_gap_does_not_consume_budget_for_unrelated_events(self):
        source = repeats(2048).replace("source a ok", "source a ok unused")
        gap, fixed = history(source, -2048), history(source, 2048)
        r = analyze(gap, fixed)
        self.assertEqual(r["schedules"], dict(left=None, right=1))
        self.assertLess(len(canonical(r).encode()), MAX_GAP_ANALYSIS)
        self.assertEqual(analyze(gap, fixed, "unused")["verdict"]["result"], "same")
        self.assertEqual(analyze(fixed, fixed)["evidence"]["result"], "same")

    def test_long_suffix_after_maximum_number_of_possible_schedules(self):
        source = repeats(2048)
        tail = [1] * 2039
        a = history(source, -9, *tail)
        b = history(source, 9, *tail)
        r = analyze(a, b)
        self.assertEqual(r["schedules"], dict(left=256, right=1))
        self.assertEqual(r["verdict"], dict(left=1, right=1, shared=1, result="same"))
        self.assertEqual(r["evidence"], dict(left=256, right=1, shared=1, result="uncertain"))

    def test_exact_bytes_and_context_are_required_for_analysis_and_rendering(self):
        a, b = history(repeats(2), -2), history(repeats(2), 2)
        ctx = pins(a, b)
        args = (a, b, "ok")
        original = analyze(a, b)
        packet = canonical(original).encode()
        result = verify_gap_analysis(packet, *args, **ctx)
        result["observed"]["left"]["gaps"].clear()
        self.assertEqual(verify_gap_analysis(packet, *args, **ctx), original)
        for forged in (
            packet + b"\n",
            packet.replace(b'"shared":1', b'"shared":0'),
            packet.replace(b'"limit":256', b'"limit":300'),
            packet.replace(b'"gaps":[1]', b'"gaps":[]'),
            packet.replace(b'"left":2', b'"left":true'),
            packet.replace(b"uncertain", b"same"),
            canonical(original["observed"]).encode(),
            bytearray(packet),
            None,
            b"x" * (MAX_GAP_ANALYSIS + 1),
        ):
            for method in (verify_gap_analysis, render_gap_analysis):
                with self.assertRaises(WireError):
                    method(forged, *args, **ctx)
        with self.assertRaises(WireError):
            verify_gap_analysis(packet, b, a, "ok", **pins(b, a))
        for wrong in (b.pin, a.snapshot, True, None):
            with self.assertRaises(WireError):
                analyze_gaps(*args, left_target=wrong, right_target=b.pin)
        for goal in ("!ok", "missing", None):
            with self.assertRaises(WireError):
                analyze(a, b, goal)
        policy, _ = parse(repeats(0))
        with self.assertRaises(WireError):
            analyze(a, Journal(replace(policy, name="different"), "desk"))
