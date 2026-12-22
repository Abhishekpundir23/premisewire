"""Order-sensitive authorization and exact single-attempt history comparison."""

import unittest
from copy import deepcopy

from examples.build_review_demo import capture
from experiments.build_review.cases import capture as jobs
from experiments.build_review.cases import invalid
from premisewire import (
    WireError,
    canonical,
    pin_build,
    render_build_review,
    review_build,
    verify_build_review,
)
from premisewire.build_review import MAX_BUILD_REVIEW
from premisewire.protocol import _hash


def compare(a, b, **modes):
    host = pin_build(a, b, **modes)
    result = review_build(a, b, expected=host)
    data = canonical(result).encode()
    checked = verify_build_review(data, a, b, expected=host)
    if checked != result:
        raise AssertionError("review does not round trip")
    return result


class TestBuildReview(unittest.TestCase):
    def setUp(self):
        self.start = capture()
        self.one = capture(unit="success")
        self.done = capture("success", "success")
        self.a = [self.start, self.one, self.done]
        self.b = [self.start, self.done]
        self.ctx = pin_build(self.a, self.b, left_mode="commits")
        self.doc = review_build(self.a, self.b, expected=self.ctx)
        self.data = canonical(self.doc).encode()

    def test_same_decision_does_not_imply_same_evidence_path(self):
        self.assertEqual(self.ctx["required"], ["Build", "Unit"])
        self.assertEqual(self.ctx["left"]["fingerprints"], [x["fingerprint"] for x in self.a])
        self.assertEqual(self.doc["context"], _hash(self.ctx))
        self.assertEqual(self.doc["left"]["publications"], [2, 3])
        self.assertEqual(self.doc["right"]["publications"], [2])
        self.assertEqual(self.doc["analysis"]["observed"]["right"]["gaps"], [1])
        self.assertEqual(
            self.doc["exact"], dict(verdict="same", evidence="uncertain", left=1, right=3, shared=1)
        )
        fixed = compare(self.a, self.b, left_mode="commits", right_mode="commits")
        self.assertEqual(fixed["exact"]["evidence"], "different")
        self.assertEqual(fixed["exact"]["shared"], 0)
        self.assertNotEqual(self.doc["context"], fixed["context"])

    def test_duplicate_and_phase_only_captures_survive_pinning_without_new_evidence(self):
        start, progress, closed = jobs("QQ"), jobs("QR"), jobs("SS")
        a = [start, start, progress, closed, closed]
        b = [start, closed]
        host = pin_build(a, b)
        report = review_build(a, b, expected=host)
        self.assertEqual(report["left"]["publications"], [4])
        self.assertEqual(report["left"]["samples"], 5)
        self.assertEqual(host["left"]["fingerprints"][0], host["left"]["fingerprints"][1])
        for changed in (a[1:], a[:-1], a[:2] + a[3:], [start, progress, progress, closed, closed]):
            with self.assertRaises(WireError):
                review_build(changed, b, expected=host)
        pending = compare([start, progress], [start, start])
        self.assertEqual(pending["changed"], [2])
        self.assertEqual(pending["left"]["unresolved"], [1, 2])
        self.assertFalse(pending["left"]["publications"])
        self.assertEqual(pending["exact"]["evidence"], "same")

    def test_reordering_equivalent_phases_requires_new_authority(self):
        a = [jobs("Q"), jobs("W"), jobs("Q"), jobs("S")]
        b = [a[0], a[-1]]
        ctx = pin_build(a, b)
        swapped = [a[0], a[2], a[1], a[3]]
        self.assertNotEqual(ctx, pin_build(swapped, b))
        with self.assertRaises(WireError):
            review_build(swapped, b, expected=ctx)

    def test_changing_a_valid_publication_mode_requires_new_report_bytes(self):
        fixed = pin_build(self.a, self.b, left_mode="commits", right_mode="commits")
        with self.assertRaises(WireError):
            verify_build_review(self.data, self.a, self.b, expected=fixed)

    def test_selected_checks_can_pass_during_an_unsuccessful_workflow(self):
        desk = [jobs("QQ"), jobs("SS", outcome="failure")]
        host = pin_build(desk, desk)
        report = review_build(desk, desk, expected=host)
        data = canonical(report).encode()
        text = render_build_review(data, desk, desk, expected=host)
        self.assertIn("selected checks are supported", text)
        self.assertIn("overall workflow did not succeed", text)

    def test_stale_desk_is_distinct_from_disagreement_about_a_completed_job(self):
        a = [jobs("QQQ"), jobs("TSS")]
        b = [jobs("QQQ"), jobs("QQS")]
        r = compare(a, b)
        self.assertEqual(r["changed"], [1, 2])
        self.assertEqual(r["left"]["blockers"], [1])
        self.assertEqual(r["right"]["unresolved"], [1, 2])
        self.assertEqual(r["exact"]["verdict"], "different")
        self.assertEqual(r["exact"]["shared"], 0)
        with self.assertRaises(WireError):
            pin_build(a, [b[0], jobs("FQS")])

    def test_completed_run_can_still_have_no_decisive_results(self):
        a = [jobs("QQQ"), jobs("KCN")]
        r = compare(a, a)
        self.assertEqual(r["left"]["run_status"], "completed")
        self.assertFalse(r["left"]["publications"])
        self.assertEqual(r["left"]["unresolved"], [1, 2, 3])
        self.assertEqual(r["analysis"]["observed"]["left"]["after"], "unknown")
        self.assertEqual(
            r["exact"], dict(verdict="same", evidence="same", left=1, right=1, shared=1)
        )

    def test_shared_sequences_require_compatible_constraints_in_both_directions(self):
        start, end = jobs("QQQQ"), jobs("SSSS")
        a = [start, jobs("SQQQ"), end]
        b = [start, jobs("SSSQ"), end]
        result = compare(a, b)
        self.assertEqual(
            result["exact"], dict(verdict="same", evidence="uncertain", left=13, right=13, shared=3)
        )
        for x, y in ((a, b), (b, a)):
            self.assertEqual(compare(x, y, left_mode="commits")["exact"]["shared"], 0)
            self.assertEqual(compare(x, y, right_mode="commits")["exact"]["shared"], 0)
        inverted = [start, jobs("QSQQ"), end]
        self.assertEqual(compare(a, inverted)["exact"]["evidence"], "different")

    def test_maximum_width_has_an_exact_answer_without_expanding_the_schedules(self):
        wide = [jobs("Q" * 16), jobs("S" * 16)]
        r = compare(wide, wide)
        self.assertEqual(r["analysis"]["verdict"]["result"], "uncertain")
        self.assertIsNone(r["analysis"]["schedules"]["left"])
        self.assertEqual(r["exact"]["verdict"], "same")
        self.assertEqual(r["exact"]["evidence"], "uncertain")
        for key in ("left", "right", "shared"):
            self.assertEqual(r["exact"][key], 5_315_654_681_981_355)
        fixed = compare(wide, wide, right_mode="commits")
        self.assertEqual(fixed["exact"]["shared"], 1)
        split = [wide[0], jobs("S" * 8 + "Q" * 8), wide[1]]
        self.assertEqual(compare(split, wide)["exact"]["shared"], 545_835**2)

    def test_summaries_use_unicode_scalar_order_and_do_not_copy_names(self):
        names = ["包", "10", "2", "__proto__", "constructor", "Private", "💻"]
        a = [jobs("Q" * 7, selected=names), jobs("FSSKSTC", selected=names)]
        host = pin_build(a, a)
        self.assertEqual(host["required"], sorted(names))
        packet = canonical(review_build(a, a, expected=host)).encode()
        result = verify_build_review(packet, a, a, expected=host)
        self.assertEqual(result["left"]["blockers"], [3, 6])
        self.assertEqual(result["left"]["unresolved"], [4, 7])
        self.assertNotIn(b"Private", packet)
        self.assertNotIn(b"example/checkout", packet)
        self.assertNotIn("Private", render_build_review(packet, a, a, expected=host))

    def test_untrusted_scope_and_packet_changes_never_produce_text(self):
        changes = dict(
            required=["Unit", "Build"],
            workflow_id=99,
            attempt=True,
            run_id=0,
            sha="0" * 40,
            repository="other/repo",
            unknown=1,
            format="premisewire/build-context/2",
            left=self.ctx["right"],
            right=dict(self.ctx["right"], mode="unknown"),
        )
        for key, value in changes.items():
            with self.subTest(key=key), self.assertRaises(WireError):
                review_build(self.a, self.b, expected={**self.ctx, key: value})
        for value in [None, {}, False, {"left": None}, {"right": []}]:
            with self.assertRaises(WireError):
                review_build(self.a, self.b, expected=value)
        for bad in (
            bytearray(self.data),
            None,
            self.data + b"\n",
            b"x" * (MAX_BUILD_REVIEW + 1),
            canonical(self.doc["analysis"]).encode(),
            self.data.replace(b'"shared":1', b'"shared":0'),
            self.data.replace(b'"samples":3', b'"samples":2'),
            self.data.replace(b'"commits"', b'"snapshots"'),
            self.data.replace(b'"changed":[]', b'"changed":[1]'),
        ):
            with self.assertRaises(WireError):
                render_build_review(bad, self.a, self.b, expected=self.ctx)
        swapped = pin_build(self.b, self.a, right_mode="commits")
        with self.assertRaises(WireError):
            verify_build_review(self.data, self.b, self.a, expected=swapped)

    def test_reject_bad_inputs_before_issuing_a_context(self):
        for name, a, b in invalid():
            with self.subTest(case=name), self.assertRaises(WireError):
                pin_build(a, b)
        for mode in ("atomic", "commit", True, None, []):
            with self.assertRaises(WireError):
                pin_build(self.a, self.b, left_mode=mode)
        for bad in (None, tuple(self.a), [self.start] * 257, [self.start, {"secret": b"bad"}]):
            with self.assertRaises(WireError):
                pin_build(bad, self.b)
        self.assertEqual(len(pin_build([self.start] * 256, self.b)["left"]["fingerprints"]), 256)

    def test_recomputed_fingerprint_cannot_hide_a_forged_receipt(self):
        changed = deepcopy(self.done)
        del changed["fingerprint"]
        changed["receipt"]["facts"].clear()
        changed["fingerprint"] = _hash(changed)
        with self.assertRaises(WireError):
            pin_build([self.start, changed], self.b)

    def test_oversize_context_is_refused_at_source(self):
        samples = deepcopy(self.b)
        for record in samples:
            record.pop("fingerprint")
            record["repository"] = "org/" + "x" * (1 << 20)
            record["fingerprint"] = _hash(record)
        with self.assertRaisesRegex(WireError, "context"):
            pin_build(samples, samples)

    def test_reports_do_not_alias_context_captures_or_prior_results(self):
        a = verify_build_review(self.data, self.a, self.b, expected=self.ctx)
        a["analysis"]["observed"]["right"]["gaps"].clear()
        a["left"]["publications"].clear()
        self.assertEqual(
            verify_build_review(self.data, self.a, self.b, expected=self.ctx), self.doc
        )
        self.assertEqual(self.ctx, pin_build(self.a, self.b, left_mode="commits"))
