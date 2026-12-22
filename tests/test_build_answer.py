"""Archive answers are projections of local first saves, always checked against fresh inputs."""

import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from examples.build_answer_demo import record_worker
from examples.build_review_demo import capture
from experiments.build_review.cases import capture as many
from premisewire import (
    WireError,
    answer_build,
    canonical,
    explain_build,
    pin_build,
    read_build_publications,
    render_build_answer,
    verify_build_answer,
)


def raw(value):
    return canonical(value).encode()


def digest(value):
    return sha256(raw(value)).hexdigest()


class Answers(unittest.TestCase):
    def setUp(self):
        self.left = [capture(), capture(unit="success"), capture("success", "success")]
        self.right = self.left[::2]
        self.host = pin_build(self.left, self.right, left_mode="commits")
        self.report = explain_build(self.left, self.right, expected=self.host)
        self.inputs = raw(self.report), self.left, self.right
        self.scope = dict(archive="release-log", revision=12, explanation=digest(self.report))
        self.row = dict(
            format="premisewire/build-publications/1",
            **self.scope,
            question=deepcopy(self.report["question"]),
            first=[101241, 101245],
        )
        self.grant = dict(
            format="premisewire/build-lookup/1", **self.scope, record=digest(self.row)
        )

    def options(self, row):
        return dict(
            expected=self.host,
            grant=dict(self.grant, record=digest(row)),
            lookup=Mock(return_value=row),
        )

    def test_one_lookup_per_operation_with_original_and_updated_findings(self):
        start = raw([self.left, self.right, self.host, self.row])
        for first, answer, evidence in [
            ([1, 2], "before", "same"),
            ([2, 1], "after", "different"),
            ([2**53 - 1, 2**53 - 1], "together", "different"),
            ([1, None], None, "uncertain"),
            ([None, 1], None, "uncertain"),
            ([None, None], None, "uncertain"),
        ]:
            options = self.options(dict(self.row, first=first))
            result = answer_build(*self.inputs, **options)
            self.assertEqual(result["original"], self.report["exact"])
            self.assertEqual(result["updated"]["evidence"], evidence)
            self.assertEqual(result["answer"], answer)
            self.assertEqual(result["updated"]["verdict"], result["original"]["verdict"])
            self.assertEqual(result["grant"], digest(options["grant"]))
            self.assertLessEqual(len(raw(result)), 4096)
            self.assertEqual(verify_build_answer(raw(result), *self.inputs, **options), result)
            text = render_build_answer(raw(result), *self.inputs, **options)
            self.assertIn("does not authorize", text)
            self.assertEqual(options["lookup"].call_count, 3)
            result["updated"].clear()
            self.assertEqual(result["original"], self.report["exact"])
        self.assertEqual(start, raw([self.left, self.right, self.host, self.row]))

    def test_projection_omits_save_numbers_and_identifiers(self):
        options = self.options(self.row)
        packet = raw(answer_build(*self.inputs, **options))
        text = render_build_answer(packet, *self.inputs, **options)
        for hidden in ["101241", "101245", "release-log", "checkout", "Unit", self.grant["record"]]:
            self.assertNotIn(hidden, packet.decode())
            self.assertNotIn(hidden, text)
        self.assertIn("job 2 before job 1", text)

    def test_inconclusive_orders_keep_the_tighter_counts(self):
        x = self.right
        expected = pin_build(x, x)
        report = explain_build(x, x, expected=expected)
        row = dict(self.row, question=report["question"], explanation=digest(report))
        opts = self.options(row)
        opts["grant"]["explanation"] = digest(report)
        opts["expected"] = expected
        args = (raw(report), x, x)
        result = answer_build(*args, **opts)
        self.assertEqual(result["original"]["shared"], 3)
        self.assertEqual(
            result["updated"], dict(left=1, right=3, shared=1, verdict="same", evidence="uncertain")
        )
        self.assertIn("still possible", render_build_answer(raw(result), *args, **opts))

    def test_no_read_for_stale_or_unsupported_grants(self):
        lookup = Mock(return_value=self.row)
        for invalid in [
            None,
            [],
            {},
            dict(self.grant, explanation="0" * 64),
            dict(self.grant, extra=None),
            dict(self.grant, format="premisewire/build-archive/1"),
            *[dict(self.grant, archive=x) for x in ("", "a" * 49, "user/path", "qa\n", 1, "ß")],
            *[dict(self.grant, revision=x) for x in (True, 0, 2**53, 1.0, [])],
            *[dict(self.grant, record=x) for x in ("A" * 64, "1" * 65, False, None, "1" * 4097)],
        ]:
            with self.assertRaises(WireError):
                answer_build(*self.inputs, expected=self.host, grant=invalid, lookup=lookup)
        lookup.assert_not_called()

    def test_invalid_packet_size_type_and_different_explanation_refused_before_read(self):
        opts = self.options(self.row)
        for packet in (None, b"", bytearray(b"x"), b"x" * 4097):
            with self.assertRaises(WireError):
                verify_build_answer(packet, *self.inputs, **opts)
        for changed in [raw(self.report) + b"\n", raw(dict(self.report, examples=None))]:
            with self.assertRaises(WireError):
                answer_build(changed, self.left, self.right, **opts)
        opts["lookup"].assert_not_called()

    def test_no_archive_question_without_uncertainty(self):
        opts = self.options(self.row)
        ctx = pin_build(self.left, self.left, left_mode="commits", right_mode="commits")
        definite = explain_build(self.left, self.left, expected=ctx)
        opts["grant"]["explanation"] = digest(definite)
        opts["expected"] = ctx
        with self.assertRaisesRegex(WireError, "no open"):
            answer_build(raw(definite), self.left, self.left, **opts)
        opts["lookup"].assert_not_called()

    def test_reissued_permission_cannot_change_the_question_or_row_shape(self):
        q = self.row["question"]
        for row in [
            None,
            [],
            {},
            dict(self.row, format="ticks"),
            dict(self.row, revision=13),
            dict(self.row, archive="another"),
            dict(self.row, explanation="1" * 64),
            dict(self.row, question=dict(q, side="left")),
            dict(self.row, question=dict(q, interval=[True, 2])),
            dict(self.row, question=dict(q, jobs=[1, 2])),
            dict(self.row, verdict="same"),
            *[
                dict(self.row, first=x)
                for x in (
                    None,
                    [],
                    [1],
                    [1, 2, 3],
                    [False, True],
                    [1, -1],
                    [0, 2],
                    [1, 2**53],
                    [1.0, 2],
                    ["2", 1],
                    "x" * 4100,
                )
            ],
        ]:
            with self.assertRaises(WireError):
                answer_build(*self.inputs, **self.options(row))

    def test_refuse_changed_record_even_when_it_would_prove_the_same_order(self):
        opts = self.options(self.row)
        result = answer_build(*self.inputs, **opts)
        replacement = dict(self.row, first=[51, 52])
        with self.assertRaises(WireError):
            verify_build_answer(raw(result), *self.inputs, **self.options(replacement))
        opts["lookup"].return_value = replacement
        with self.assertRaises(WireError):
            answer_build(*self.inputs, **opts)

    def test_refuse_replay_under_an_extra_poll_or_another_attempt_without_io(self):
        opts = self.options(self.row)
        packet = raw(answer_build(*self.inputs, **opts))
        for changed in (
            self.right + [self.right[-1]],
            [many("QQ", attempt=2), many("SS", attempt=2)],
        ):
            a = self.left if changed[0] == self.right[0] else changed
            updated = pin_build(a, changed, left_mode="commits")
            opts["expected"] = updated
            with self.assertRaises(WireError):
                verify_build_answer(packet, self.inputs[0], a, changed, **opts)
            with self.assertRaises(WireError):
                answer_build(raw(explain_build(a, changed, expected=updated)), a, changed, **opts)
        opts["lookup"].assert_called_once_with()

    def test_recheck_grant_and_inputs_after_host_io(self):
        for action in ("permission", "context", "history", "both"):
            explanation, a, b = deepcopy(self.inputs)
            host = deepcopy(self.host)
            grant = deepcopy(self.grant)

            def changed(action=action, grant=grant, host=host, a=a, b=b):
                if action == "permission":
                    grant["revision"] += 1
                if action == "context":
                    host["attempt"] += 1
                if action in ("history", "both"):
                    b.append(b[-1])
                if action == "both":
                    host.update(pin_build(a, b, left_mode="commits"))
                return self.row

            with self.assertRaises(WireError):
                answer_build(explanation, a, b, expected=host, grant=grant, lookup=changed)

    def test_read_error_is_not_a_missing_entry(self):
        opts = self.options(self.row)
        opts["lookup"].side_effect = OSError("secret database name")
        with self.assertRaises(WireError) as error:
            answer_build(*self.inputs, **opts)
        self.assertNotIn("secret", str(error.exception))

    def test_all_fields_and_bytes_matter(self):
        opts = self.options(self.row)
        result = answer_build(*self.inputs, **opts)
        for data in [
            raw(result) + b"\n",
            raw(self.report),
            raw(dict(result, extra=0)),
            *[raw(dict(result, **{k: None})) for k in result],
        ]:
            with self.assertRaises(WireError):
                verify_build_answer(data, *self.inputs, **opts)


class Archive(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.a = [many(s) for s in ("QQQ", "SQQ", "SSQ", "SSS")]
        self.b = [self.a[0], self.a[1], self.a[-1]]
        self.ctx = pin_build(self.a, self.b, left_mode="commits")
        self.report = explain_build(self.a, self.b, expected=self.ctx)
        self.path = self.root / "private.db"

    def read(self, target):
        permission = dict(
            format="premisewire/build-archive/1",
            archive="source",
            revision=42,
            target=target,
            explanation=digest(self.report),
        )
        return read_build_publications(
            self.path, raw(self.report), self.a, self.b, expected=self.ctx, permission=permission
        )

    def test_read_only_projection_from_committed_groups_and_gaps(self):
        for timeline, kind, positions in [
            (self.a, "commit", [2, 3]),
            (self.b, "commit", [2, 2]),
            (self.b, "gap", [None, None]),
        ]:
            self.path = self.root / f"{kind}-{len(timeline)}.db"
            target = record_worker(self.path, "right", timeline, kind=kind)
            before = self.path.read_bytes()
            row = self.read(target)
            self.assertEqual(row["first"], positions)
            self.assertEqual(row["question"], dict(jobs=[2, 3], interval=[2, 3], side="right"))
            self.assertEqual(self.path.read_bytes(), before)

    def test_an_observation_can_split_a_gap_but_never_a_recorded_commit(self):
        for kind in ("commit", "gap"):
            self.path = self.root / kind
            target = record_worker(self.path, "right", self.a[::3], kind=kind)
            if kind == "gap":
                self.assertEqual(self.read(target)["first"], [None, None])
            else:
                with self.assertRaisesRegex(WireError, "conflicts"):
                    self.read(target)

    def test_gap_after_a_conflicting_group_cannot_explain_an_earlier_poll(self):
        target = record_worker(self.path, "right", [self.a[0], many("QSQ"), self.a[-1]], kind="gap")
        with self.assertRaisesRegex(WireError, "conflicts"):
            self.read(target)

    def test_same_closing_snapshot_can_hide_a_conflicting_archive_prefix(self):
        target = record_worker(self.path, "right", [self.a[0], many("QSQ"), *self.a[2:]])
        with self.assertRaisesRegex(WireError, "conflicts"):
            self.read(target)

    def test_reject_different_desk_snapshot_and_pin(self):
        for side, series, pin in (
            ("left", self.a, None),
            ("right", self.a[:-1], None),
            ("right", self.a, "f" * 64),
        ):
            self.path = self.root / f"{side}-{len(series)}"
            target = record_worker(self.path, side, series)
            with self.assertRaises(WireError):
                self.read(pin or target)

    def test_bad_permission_never_opens_archive_and_missing_file_stays_missing(self):
        with patch("premisewire.build_archive.JournalStore") as factory:
            with self.assertRaises(WireError):
                self.read(None)
            factory.assert_not_called()
        with self.assertRaises(WireError) as error:
            self.read("0" * 64)
        self.assertNotIn("private", str(error.exception))
        self.assertFalse(self.path.exists())
