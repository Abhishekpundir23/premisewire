"""An explanation is recomputed from the local observations and independent pin."""

import unittest
from copy import deepcopy

from examples.build_review_demo import capture
from experiments.build_review.cases import capture as jobs
from experiments.build_review.cases import invalid
from premisewire import (
    WireError,
    canonical,
    explain_build,
    pin_build,
    render_build_explanation,
    review_build,
    verify_build_explanation,
    verify_build_review,
)


def plan(a, b, **modes):
    host = pin_build(a, b, **modes)
    result = explain_build(a, b, expected=host)
    packet = canonical(result).encode()
    checked = verify_build_explanation(packet, a, b, expected=host)
    assert checked == result
    original = review_build(a, b, expected=host)
    assert checked["context"] == original["context"]
    assert checked["exact"] == original["exact"]
    return result


class ExplanationTest(unittest.TestCase):
    def setUp(self):
        self.a = [capture(), capture(unit="success"), capture("success", "success")]
        self.b = [self.a[0], self.a[-1]]
        self.ctx = pin_build(self.a, self.b, left_mode="commits")

    def test_the_lookup_uses_pinned_positions_even_in_reverse_job_order(self):
        doc = plan(self.a, self.b, left_mode="commits")
        self.assertIsNone(doc["reason"])
        self.assertEqual(doc["format"], "premisewire/build-explanation/1")
        self.assertEqual(doc["question"], dict(side="right", jobs=[2, 1], interval=[1, 2]))
        self.assertEqual(doc["examples"], dict(matching=[[2], [1]], alternative=[[1, 2]]))
        for answer, branch in doc["outcomes"].items():
            match = answer == "before"
            self.assertEqual(
                branch,
                dict(left=1, right=1, shared=int(match), evidence="same" if match else "different"),
            )
        self.assertEqual(len(doc["outcomes"]), 3)
        self.assertEqual(doc["exact"]["evidence"], "uncertain")

    def test_confirmed_joint_save_needs_a_joint_save_at_the_other_desk(self):
        doc = plan(self.b, self.b, right_mode="commits")
        self.assertEqual(doc["examples"], dict(matching=[[1, 2]], alternative=[[1], [2]]))
        self.assertEqual(doc["outcomes"]["together"]["evidence"], "same")
        self.assertEqual(doc["outcomes"]["before"]["shared"], 0)
        self.assertEqual(doc["question"]["side"], "left")

    def test_repeated_polls_and_phase_only_changes_count_as_interval_endpoints(self):
        right = [jobs(s) for s in ("QQQ", "QQQ", "RRR", "SSS")]
        left = [jobs(s) for s in ("QQQ", "SQQ", "SSS")]
        doc = plan(left, right)
        self.assertEqual(doc["question"], dict(side="right", jobs=[1, 2], interval=[3, 4]))
        self.assertEqual(
            doc["outcomes"]["before"], dict(left=3, right=5, shared=3, evidence="uncertain")
        )
        self.assertEqual(doc["outcomes"]["after"]["evidence"], "different")
        self.assertEqual(doc["examples"]["alternative"], [[1, 2, 3]])

    def test_two_incomplete_orders_can_have_only_one_shared_grouping(self):
        def frames(middle):
            return [jobs(s) for s in ("QQQ", middle, "SSS")]

        doc = plan(frames("SQQ"), frames("SSQ"))
        self.assertEqual(doc["examples"], dict(matching=[[1], [2], [3]], alternative=[[1, 2], [3]]))
        self.assertEqual(doc["question"], dict(side="right", jobs=[1, 2], interval=[1, 2]))
        self.assertEqual(doc["outcomes"]["before"]["evidence"], "uncertain")
        self.assertEqual(doc["exact"]["shared"], 1)

    def test_choose_a_known_counterpart_ahead_of_a_mutual_gap(self):
        a = [jobs(s) for s in ("QQQQ", "SSSQ", "SSSS")]
        b = [jobs(s) for s in ("QQQQ", "SSQQ", "SSSS")]
        doc = plan(a, b)
        self.assertEqual(doc["question"], dict(side="left", jobs=[2, 3], interval=[1, 2]))
        self.assertEqual(
            doc["examples"], dict(matching=[[1, 2], [3], [4]], alternative=[[1, 2, 3], [4]])
        )
        self.assertEqual(doc["outcomes"]["before"]["shared"], 3)

    def test_unrestricted_other_side_can_leave_every_answer_open(self):
        doc = plan(self.b, self.b)
        for branch in doc["outcomes"].values():
            self.assertEqual(branch, dict(left=1, right=3, shared=1, evidence="uncertain"))

    def test_sixteen_jobs_are_partitioned_exactly_without_a_list_of_paths(self):
        both = [jobs("Q" * 16), jobs("S" * 16)]
        doc = plan(both, both)
        self.assertEqual(doc["outcomes"]["together"]["left"], 230283190977853)
        for key in ("left", "shared"):
            self.assertEqual(sum(v[key] for v in doc["outcomes"].values()), 5315654681981355)
        self.assertEqual(doc["outcomes"]["before"], doc["outcomes"]["after"])
        self.assertEqual(doc["examples"]["alternative"], [[1], list(range(2, 17))])

    def test_empty_or_identical_history_needs_no_question(self):
        for a in ([jobs("QQ"), jobs("CK")], self.a):
            result = plan(a, a)
            self.assertEqual(result["exact"]["evidence"], "same")
            for key in ("question", "outcomes", "examples", "reason"):
                self.assertIsNone(result[key])

    def test_missing_takes_priority_over_an_order_dispute(self):
        a = [jobs(s) for s in ("QQQQ", "SQQQ", "SSFF")]
        b = [jobs(s) for s in ("QQQQ", "QSQQ", "SSQQ")]
        doc = plan(a, b)
        self.assertEqual(doc["reason"], dict(kind="missing", jobs=[3], left=[3], right=[None]))
        self.assertEqual(plan(b, a)["reason"]["left"], [None])
        for key in ("question", "outcomes", "examples"):
            self.assertIsNone(doc[key])

    def test_conflicting_order_or_known_tie_explains_difference(self):
        opposite = [capture(), capture(build="success"), self.a[-1]]
        self.assertEqual(
            plan(self.a, opposite)["reason"],
            dict(kind="order", jobs=[1, 2], left=[3, 2], right=[2, 3]),
        )
        self.assertEqual(
            plan(self.a, self.b, right_mode="commits")["reason"],
            dict(kind="tie", jobs=[1, 2], left=[3, 2], right=[2, 2]),
        )

    def test_a_generic_review_cannot_be_used_as_an_explanation_or_vice_versa(self):
        a, b = self.a, self.b
        review = canonical(review_build(a, b, expected=self.ctx)).encode()
        packet = canonical(explain_build(a, b, expected=self.ctx)).encode()
        with self.assertRaises(WireError):
            verify_build_review(packet, a, b, expected=self.ctx)
        with self.assertRaises(WireError):
            verify_build_explanation(review, a, b, expected=self.ctx)

    def test_changed_example_question_count_original_or_mode_never_renders(self):
        doc = explain_build(self.a, self.b, expected=self.ctx)
        packet = canonical(doc).encode()
        for path in (
            ("exact", "shared"),
            ("examples", "matching"),
            ("examples", "alternative"),
            ("question", "interval"),
            ("question", "jobs"),
            ("outcomes", "before", "left"),
        ):
            changed = deepcopy(doc)
            target = changed
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = True
            with self.subTest(path=path), self.assertRaises(WireError):
                render_build_explanation(
                    canonical(changed).encode(), self.a, self.b, expected=self.ctx
                )
        for changed in (packet + b"\n", bytearray(packet), None, b"?" * ((1 << 20) + 1)):
            with self.assertRaises(WireError):
                verify_build_explanation(changed, self.a, self.b, expected=self.ctx)
        for ctx in (pin_build(self.a, self.b), dict(self.ctx, attempt=True), [], None):
            with self.assertRaises(WireError):
                verify_build_explanation(packet, self.a, self.b, expected=ctx)
        for _, left, right in invalid():
            with self.assertRaises(WireError):
                explain_build(left, right, expected=self.ctx)
        with self.assertRaises(WireError):
            explain_build(self.a, [self.b[0], *self.b], expected=self.ctx)

    def test_report_components_are_detached(self):
        doc = plan(self.a, self.b)
        doc["examples"]["matching"][0].append(20)
        doc["outcomes"]["before"]["shared"] = -1
        self.assertEqual(doc["examples"]["alternative"], [[1, 2]])
        self.assertEqual(doc["exact"]["shared"], 1)
        self.assertEqual(plan(self.a, self.b)["examples"]["matching"], [[2], [1]])

    def test_evidence_conflicts_explain_positions_without_printing_private_names(self):
        names = ["私用", "9", "10", "Private"]

        def frame(spec):
            return jobs(spec, selected=names)

        def render(a, b, **modes):
            ctx = pin_build(a, b, **modes)
            packet = canonical(explain_build(a, b, expected=ctx)).encode()
            text = render_build_explanation(packet, a, b, expected=ctx)
            for private in ("example/checkout", "Private", "私用"):
                self.assertNotIn(private, text)
                self.assertNotIn(private.encode(), packet)
            self.assertNotIn("hypothetical", text)
            return text

        start, end = frame("QQQQ"), frame("SSSS")
        left = [start, frame("SQQQ"), end]
        right = [start, frame("QQSQ"), end]
        self.assertIn("job 4 appeared at capture 2 before job 1 at capture 3", render(left, right))
        tied = render(left, [start, end], right_mode="commits")
        self.assertIn("jobs 1 and 4 were saved together at capture 2", tied)
        self.assertIn("Only the left desk", render(left, right[:-1]))
        self.assertIn("Only the right desk", render(right[:-1], left))
        self.assertIn(
            "Evidence history is the same",
            render([start, end], [start, end], left_mode="commits", right_mode="commits"),
        )

    def test_full_length_series_uses_the_last_local_interval(self):
        a = [self.b[0]] * 255 + [self.b[-1]]
        doc = plan(a, self.a)
        self.assertEqual(doc["question"], dict(side="left", jobs=[2, 1], interval=[255, 256]))
        with self.assertRaises(WireError):
            explain_build([a[0], *a], self.a, expected=pin_build(a, self.a))
