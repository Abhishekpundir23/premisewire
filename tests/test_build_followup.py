"""A second archive question depends on the exact first question and its answer."""

import unittest
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from examples.build_answer_demo import record_worker
from experiments.build_review.cases import capture
from premisewire import (
    WireError,
    answer_build,
    answer_build_followup,
    canonical,
    explain_build,
    pin_build,
    plan_build_followup,
    read_build_followup_publications,
    verify_build_followup,
    verify_build_followup_answer,
)
from premisewire._build_conditions import _block


def raw(value):
    return canonical(value).encode()


def digest(value):
    return sha256(raw(value)).hexdigest()


def record(request, positions, archive="qa", revision=3):
    scope = dict(archive=archive, revision=revision, explanation=digest(request))
    row = dict(
        format="premisewire/build-publications/1",
        **scope,
        question=deepcopy(request["question"]),
        first=positions,
    )
    grant = dict(format="premisewire/build-lookup/1", **scope, record=digest(row))
    return row, grant


def prepare(left="QQ SS", right=None, positions=(1, 2), **modes):
    a, b = ([capture(codes) for codes in desk.split()] for desk in (left, right or left))
    expected = pin_build(a, b, **modes)
    report = explain_build(a, b, expected=expected)
    row, grant = record(report, list(positions))
    inputs = (raw(report), a, b)
    options = dict(expected=expected, grant=grant, lookup=Mock(return_value=row))
    previous = answer_build(*inputs, **options)
    options["lookup"].reset_mock()
    return (raw(previous), *inputs), options


def ask(plan, args, options, positions, **scope):
    row, grant = record(plan, positions, **scope)
    return answer_build_followup(
        raw(plan), *args, **options, next_grant=grant, next_lookup=lambda: row
    )


class Planning(unittest.TestCase):
    def test_all_marked_comparisons_in_one_five_job_interval(self):
        # Enumerate the full orders, including the unmentioned jobs, once.
        orders = [t for t in product(range(5), repeat=5) if set(t) == set(range(max(t) + 1))]
        self.assertEqual(len(orders), 541)
        for i, j in combinations(range(5), 2):
            for x, y in product(("before", "together", "after"), repeat=2):
                checks = [(0, 1, x), (i, j, y)]
                allowed = {
                    "before": int.__lt__,
                    "together": int.__eq__,
                    "after": int.__gt__,
                }
                exact = sum(all(allowed[z](t[a], t[b]) for a, b, z in checks) for t in orders)
                self.assertEqual(_block(5, checks), exact, checks)

    def test_reject_missing_or_settled_first_answer(self):
        for args, opts in [
            prepare(positions=(None, 5)),
            prepare(right="QQ SQ SS"),
            prepare(right="QQ SQ SS", positions=(2, 1)),
        ]:
            with self.assertRaisesRegex(WireError, "complete first answer"):
                plan_build_followup(*args, **opts)

    def test_exact_large_counts_and_cross_desk_ranking(self):
        wide = "Q" * 16 + " " + "S" * 16
        args, opts = prepare(wide)
        plan = plan_build_followup(*args, **opts)
        self.assertEqual(plan["candidates"], 239)
        self.assertEqual(plan["question"], dict(jobs=[1, 2], interval=[1, 2], side="right"))
        self.assertEqual(plan["original"]["right"], 5315654681981355)
        self.assertEqual(plan["outcomes"]["before"]["shared"], 2542685745501751)
        self.assertLessEqual(len(raw(plan)), 4096)
        self.assertEqual(verify_build_followup(raw(plan), *args, **opts), plan)
        args, opts = prepare(wide, positions=(1, 1), left_mode="commits")
        plan = plan_build_followup(*args, **opts)
        self.assertEqual(plan["candidates"], 119)
        self.assertEqual(plan["additional"], 1)
        self.assertEqual(plan["outcomes"]["together"]["right"], 10641342970443)

    def test_disjoint_pairs_with_non_decisive_job_and_reversed_question(self):
        args, opts = prepare("QQQQQ SSSSQ", "QQQQQ QQSSQ SSSSQ")
        self.assertEqual(opts["lookup"].return_value["question"]["jobs"], [4, 1])
        plan = plan_build_followup(*args, **opts)
        self.assertEqual(plan["question"]["jobs"], [2, 3])
        self.assertEqual(plan["additional"], 2)
        self.assertEqual(
            plan["outcomes"]["after"], dict(left=13, right=9, shared=9, evidence="uncertain")
        )
        result = ask(plan, args, opts, [3, 2])
        self.assertEqual(result["updated"]["evidence"], "uncertain")

    def test_same_desk_repeated_job_and_permission(self):
        args, opts = prepare("QQQ SSS", "QQQ SQQ SSQ SSS", (10, 20))
        plan = plan_build_followup(*args, **opts)
        self.assertEqual(plan["question"]["jobs"], [2, 3])
        self.assertEqual(plan["additional"], 1)
        self.assertEqual(plan["original"]["left"], 5)
        for pos, relation, count, state in [
            (30, "before", 1, "same"),
            (20, "together", 1, "different"),
            (10, "after", 3, "different"),
            (None, None, 5, "uncertain"),
        ]:
            result = ask(plan, args, opts, [20, pos])
            self.assertEqual(result["answer"], relation)
            self.assertEqual(result["updated"]["left"], count)
            self.assertEqual(result["updated"]["evidence"], state)
        for invalid in ([10, 30], [None, 30], [None, None]):
            with self.assertRaisesRegex(WireError, "inconsistent"):
                ask(plan, args, opts, invalid)
        for scope in ({"archive": "other"}, {"revision": 4}):
            row, grant = record(plan, [20, 30], **scope)
            reader = Mock(return_value=row)
            with self.assertRaisesRegex(WireError, "same archive revision"):
                answer_build_followup(
                    raw(plan), *args, **opts, next_grant=grant, next_lookup=reader
                )
            reader.assert_not_called()

    def test_known_order_across_intervals_including_partial_answers(self):
        args, opts = prepare("QQQQ SSQQ SSQQ SSSS", "QQQQ SQQQ SSQQ SSSQ SSSS", (5, 6))
        plan = plan_build_followup(*args, **opts)
        self.assertEqual(plan["question"], dict(jobs=[3, 4], side="left", interval=[3, 4]))
        self.assertEqual(ask(plan, args, opts, [7, 8])["updated"]["evidence"], "same")
        for invalid in ([5, 7], [6, None], [None, 4]):
            with self.assertRaisesRegex(WireError, "inconsistent"):
                ask(plan, args, opts, invalid)


class Handoff(unittest.TestCase):
    def setUp(self):
        self.args, self.opts = prepare(positions=(107641, 107642))
        self.plan = plan_build_followup(*self.args, **self.opts)
        self.old = self.opts["lookup"].return_value
        self.new, self.grant = record(self.plan, [2, 2], archive="release-archive", revision=6)
        self.inputs = raw(self.plan), *self.args
        self.opts["lookup"].reset_mock()
        self.checks = dict(
            **self.opts, next_grant=self.grant, next_lookup=Mock(return_value=self.new)
        )

    def test_recheck_order_and_privacy(self):
        events = []

        def read(which, row):
            def lookup():
                events.append(which)
                return row

            return lookup

        self.checks.update(lookup=read(1, self.old), next_lookup=read(2, self.new))
        result = answer_build_followup(*self.inputs, **self.checks)
        self.assertEqual(events, [1, 2, 1])
        self.assertEqual(result["updated"]["verdict"], "same")
        self.assertEqual(result["updated"]["evidence"], "different")
        self.assertEqual(result["plan"], digest(self.plan))
        self.assertEqual(result["grant"], digest(self.grant))
        self.assertEqual(
            verify_build_followup_answer(raw(result), *self.inputs, **self.checks), result
        )
        self.assertEqual(events, [1, 2, 1] * 2)
        for hidden in [b"107641", b"release-archive", self.grant["record"].encode()]:
            self.assertNotIn(hidden, raw(result) + raw(self.plan))

    def test_invalid_packets_and_permission_cannot_open_second_record(self):
        for data in (b"", None, bytearray(b"x"), b"x" * 4097):
            with self.assertRaises(WireError):
                verify_build_followup_answer(data, *self.inputs, **self.checks)
            with self.assertRaises(WireError):
                answer_build_followup(data, *self.args, **self.checks)
            with self.assertRaises(WireError):
                verify_build_followup(data, *self.args, **self.opts)
        self.opts["lookup"].assert_not_called()
        for forged in (dict(self.plan, candidates=True), dict(self.plan, extra=False)):
            _, grant = record(forged, [2, 2])
            with self.assertRaises(WireError):
                answer_build_followup(
                    raw(forged), *self.args, **dict(self.checks, next_grant=grant)
                )
        for grant in [self.opts["grant"], dict(self.grant, revision=True), dict(self.grant, x=0)]:
            with self.assertRaises(WireError):
                answer_build_followup(*self.inputs, **dict(self.checks, next_grant=grant))
        with self.assertRaises(WireError):
            answer_build_followup(
                self.inputs[0], self.args[0] + b" ", *self.args[1:], **self.checks
            )
        self.checks["next_lookup"].assert_not_called()

    def test_reject_changed_issued_answers_and_unknown_rows(self):
        result = answer_build_followup(*self.inputs, **self.checks)
        for packet in (
            raw(result) + b"\n",
            raw(dict(result, answer=None)),
            raw(dict(result, updated={})),
        ):
            with self.assertRaises(WireError):
                verify_build_followup_answer(packet, *self.inputs, **self.checks)
        for row in (
            dict(self.new, question=self.old["question"]),
            dict(self.new, first=[True, 4]),
            dict(self.new, first=[0, 1]),
            dict(self.new, first=[1, 2**53]),
            dict(self.new, x=1),
        ):
            options = dict(
                self.checks,
                next_lookup=lambda row=row: row,
                next_grant=dict(self.grant, record=digest(row)),
            )
            with self.assertRaises(WireError):
                answer_build_followup(*self.inputs, **options)

    def test_grants_remain_bound_across_all_three_reads(self):
        for which, at in product(("grant", "next_grant"), (1, 2, 3)):
            with self.subTest(grant=which, at=at):
                options = deepcopy(self.checks)
                calls = []

                def read(row, calls=calls, options=options, which=which, at=at):
                    calls.append(1)
                    if len(calls) == at:
                        options[which]["revision"] += 1
                    return row

                options.update(
                    lookup=lambda f=read: f(self.old), next_lookup=lambda f=read: f(self.new)
                )
                with self.assertRaises(WireError):
                    answer_build_followup(*self.inputs, **options)
                self.assertEqual(len(calls), at)

    def test_recheck_context_and_old_record_after_second_read(self):
        for change in ("record", "context", "history"):
            args = deepcopy(self.inputs)
            options = deepcopy(self.checks)

            def replace(change=change, args=args, options=options):
                if change == "record":
                    options["lookup"].return_value["first"][0] -= 1
                elif change == "context":
                    options["expected"]["attempt"] = True
                else:
                    args[-1].append(args[-1][-1])
                return self.new

            options["next_lookup"] = replace
            with self.assertRaises(WireError):
                answer_build_followup(*args, **options)

    def test_callback_errors_are_private(self):
        self.checks["next_lookup"].side_effect = RuntimeError("private-file")
        with self.assertRaisesRegex(WireError, "authorized publication") as caught:
            answer_build_followup(*self.inputs, **self.checks)
        self.assertNotIn("private-file", str(caught.exception))

    def test_projection_requires_independent_pin_and_stable_file(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        path = temp / "release.sqlite"
        target = record_worker(path, "right", self.args[-1])
        permission = dict(
            format="premisewire/build-archive/1",
            target=target,
            explanation=digest(self.plan),
            archive="release-archive",
            revision=6,
        )

        def read(path=path, permission=permission):
            return read_build_followup_publications(
                path, *self.inputs, **self.opts, permission=permission
            )

        with patch("premisewire.build_followup._monitor") as opening:
            with self.assertRaises(WireError):
                read(permission=dict(permission, explanation=self.old["explanation"]))
            opening.assert_not_called()
        with self.assertRaises(WireError):
            read(permission=dict(permission, target="0" * 64))
        self.assertEqual(read()["first"], [1, 1])
        for invalid in (temp / "missing", "private\x00file"):
            with self.assertRaises(WireError):
                read(invalid)
        self.assertFalse((temp / "missing").exists())

        def changed():
            path.rename(temp / "replaced")
            return self.old

        reads = iter([lambda: self.old, changed])
        self.opts["lookup"] = lambda: next(reads)()
        with self.assertRaises(WireError):
            read()

    def test_same_desk_projection_reuses_one_position(self):
        args, opts = prepare("QQQ SSS", "QQQ SQQ SSQ SSS")
        plan = plan_build_followup(*args, **opts)
        path = Path(self.enterContext(TemporaryDirectory())) / "qa.sqlite"
        pin = record_worker(path, "left", args[-1])
        permission = dict(
            format="premisewire/build-archive/1",
            target=pin,
            archive="qa",
            revision=3,
            explanation=digest(plan),
        )
        row = read_build_followup_publications(
            path, raw(plan), *args, **opts, permission=permission
        )
        self.assertEqual(row["first"], [2, 3])
