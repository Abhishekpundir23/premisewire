"""The portable table grammar, trust boundary, local reuse and exact policy diff."""

import json
import random
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from experiments.interval.corpus import cases
from experiments.tables import ARTIFACTS, artifacts, binding, fixture, host, study
from experiments.tables.peers import exchange
from integrations.opa.adapter import GOALS
from premisewire import WireError, canonical
from premisewire.decision_table import (
    MAX_TABLE,
    compare_tables,
    compile_table,
    decide_table,
    offer_table,
    prepare_table,
    verify_table,
)

NODE = shutil.which("node")
FIELDS = ("current", "continuous", "citation")
VALUES = ("yes", "no", "unknown")


def pin(raw):
    return sha256(raw).hexdigest()


def checked(raw, approval):
    return prepare_table(raw, dict(approval, artifact=pin(raw)))


class Tables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = artifacts(fixture)
        cls.case = next(c for c in cases() if c.split == "test" and c.scenario == "recovered1")

    def setUp(self):
        self.record = host(self.case, "v1")
        self.approved = self.record["table"]
        self.raw = self.store[self.approved["artifact"]]
        self.source = self.store[self.approved["rego"]]
        self.table = prepare_table(self.raw, self.approved)
        self.args = (lambda: self.record, lambda: self.case.feed, self.store.__getitem__)

    def compile(self, callback, goals=GOALS):
        return compile_table(
            self.source, rego_pin=pin(self.source), goals=list(goals), evaluate=callback
        )

    def test_forward_and_reverse_query_all_and_freeze_outputs(self):
        visits = []
        reused = {}

        def mutable(raw, facts):
            visits.append(tuple(facts[k] for k in FIELDS))
            reused.update(fixture(raw, facts))
            facts.clear()
            return reused

        raw = self.compile(mutable)
        self.assertEqual(raw, self.raw)
        self.assertEqual(pin(raw), ARTIFACTS["v1"])
        inputs = list(product(VALUES, repeat=3))
        self.assertEqual(visits, inputs + inputs[::-1])
        for triple in inputs:
            facts = dict(zip(FIELDS, triple, strict=True))
            answer = self.table.evaluate(facts)
            self.assertEqual(answer, fixture(self.source, facts))
            answer.clear()
            self.assertEqual(len(self.table.evaluate(facts)), 4)

    def test_nondeterminism_is_a_whole_build_error(self):
        calls = 0

        def changing(raw, facts):
            nonlocal calls
            calls += 1
            out = fixture(raw, facts)
            if calls == 54:
                out[GOALS[0]] = "conflict"
            return out

        with self.assertRaisesRegex(WireError, "changed"):
            self.compile(changing)

    def test_source_pin_and_goal_schema_precede_evaluation(self):
        for goals in ([], ["a", "a"], ["!x"], ["F"], [3], ["x" * 65], [f"g{n}" for n in range(33)]):
            with self.assertRaises(WireError):
                self.compile(self.fail, goals)
        for raw in (b"", self.source + b" ", bytearray(self.source), b"x" * 65537):
            with self.assertRaises(WireError):
                compile_table(raw, rego_pin=pin(self.source), goals=list(GOALS), evaluate=self.fail)

    def test_exact_input_and_output_schema(self):
        ok = dict.fromkeys(GOALS, "unknown")
        for invalid in (
            None,
            [ok],
            {},
            dict(ok, extra="unknown"),
            dict(ok, **{GOALS[1]: True}),
            dict(ok, **{GOALS[3]: "maybe"}),
        ):
            with self.assertRaises(WireError):
                self.compile(Mock(return_value=invalid))
        facts = dict.fromkeys(FIELDS, "yes")
        for invalid in (
            None,
            [],
            {},
            dict(facts, other="yes"),
            dict(facts, current=True),
            dict(facts, continuous="Y"),
            dict(facts, citation=""),
        ):
            with self.assertRaises(WireError):
                self.table.evaluate(invalid)

    def test_upper_bound_goal_names_fit(self):
        goals = [f"g{i:02d}" + "a" * 61 for i in range(32)]
        raw = self.compile(lambda *_: dict.fromkeys(goals, "supported"), goals)
        self.assertLessEqual(len(raw), MAX_TABLE)
        table = checked(raw, dict(self.approved, goals=goals))
        self.assertEqual(list(table.evaluate(dict.fromkeys(FIELDS, "unknown"))), goals)

    def test_reject_malformed_rows_even_when_artifact_digest_is_correct(self):
        lines = self.raw.splitlines(keepends=True)
        corrupted = [
            b"".join(lines[:-1]),
            b"".join(lines + [lines[-1]]),
            b"".join(lines[:4] + [lines[5]] + lines[5:]),
            b"".join(lines[:4] + [lines[5], lines[4]] + lines[6:]),
            self.raw[:-1],
            self.raw + b"\n",
            self.raw.replace(b"\n", b"\r\n"),
            self.raw.replace(b"YYY ", b"YYY  "),
            self.raw.replace(b"YYN ", b"YNN "),
            self.raw.replace(b"pwtable 1", b"pwtable 2"),
            self.raw.replace(b"current", b"now"),
            self.raw.replace(b"citation\n", b"citation new\n"),
            self.raw.replace(b"RSSR", b"RSS"),
            self.raw.replace(b"RSSR", b"XSSR"),
            self.raw.replace(b"RSSR", b"\xd2SSR"),
            b"x" * (MAX_TABLE + 1),
            b"",
        ]
        for raw in corrupted:
            with self.subTest(raw=raw[:20]), self.assertRaises(WireError):
                checked(raw, self.approved)

    def test_binding_is_external_and_prepared_table_immutable(self):
        for update in (
            dict(artifact="a" * 64),
            dict(rego="0" * 64),
            dict(goals=list(reversed(GOALS))),
            dict(extra=True),
        ):
            with self.assertRaises(WireError):
                prepare_table(self.raw, dict(self.approved, **update))
        self.approved["goals"].reverse()
        with self.assertRaises(WireError):
            decide_table(*self.args[:2], lambda _: self.table)
        with self.assertRaises(AttributeError):
            self.table._rows = ()
        with self.assertRaises(WireError):
            self.table.__init__(self.raw, binding("v1"))
        with self.assertRaises(TypeError):
            deepcopy(self.table)
        with self.assertRaises(TypeError):
            self.table.__setstate__(["a" * 64, "b" * 64, GOALS, ("CCCC",) * 27])
        self.assertEqual(list(self.table.evaluate(dict.fromkeys(FIELDS, "yes"))), list(GOALS))

    def test_receipt_domain_exact_bindings_and_freshness(self):
        stamp = offer_table(*self.args, rego=fixture)
        result = verify_table(stamp, *self.args[:2], lambda _: self.table)
        self.assertEqual(result, decide_table(*self.args))
        self.assertEqual(
            stamp,
            sha256(b"premisewire/decision-table/1\n" + canonical(result).encode() + b"\n").digest(),
        )
        self.assertEqual(offer_table(*self.args), stamp)
        for bad in (None, stamp[:-1], stamp + b"\n", bytearray(stamp), stamp.hex()):
            with self.assertRaisesRegex(WireError, "table delivery differs"):
                verify_table(bad, *self.args)
        for changes in (
            dict(epoch=2),
            dict(reviewer="peer"),
            dict(table=binding("v2")),
            dict(table=dict(self.approved, artifact="a" * 64)),
        ):
            old = self.record
            self.record = dict(old, **changes)
            with self.assertRaisesRegex(WireError, "table delivery differs"):
                verify_table(stamp, *self.args, rego=fixture)
            self.record = old

    def test_reuse_never_skips_authority_or_feed_checks(self):
        for mode in ("prepared", "raw", "rego"):
            for gate in range(1, 6):
                with self.subTest(mode=mode, gate=gate):
                    auth = Mock(side_effect=[self.record] * (gate - 1) + [{"grant": "none"}])
                    feed = Mock(return_value=self.case.feed)
                    loader = (
                        Mock(return_value=self.table)
                        if mode == "prepared"
                        else Mock(side_effect=self.store.__getitem__)
                    )
                    callback = Mock(side_effect=fixture) if mode == "rego" else None
                    self.assertEqual(
                        verify_table(b"x", auth, feed, loader, rego=callback), {"action": "deny"}
                    )
                    self.assertEqual(auth.call_count, gate)
                    self.assertEqual(feed.call_count, int(gate > 1))
                    self.assertEqual(loader.call_count, int(gate > 2))
                    if callback is not None:
                        self.assertEqual(callback.call_count, int(gate > 3))
        self.record["expected"] = "1" * 64
        with self.assertRaises(WireError):
            decide_table(*self.args[:2], self.fail)

    def test_mutating_a_shared_approval_during_load_stops_delivery(self):
        def load(_):
            self.record["table"]["goals"].reverse()
            return self.table

        self.assertIsNone(offer_table(*self.args[:2], load))
        for grant in ("none", "status", "receipt"):
            self.record = {"grant": grant}
            self.assertIsNone(offer_table(self.args[0], self.fail, self.fail))

    def test_unchanged_table_outputs_still_require_the_new_source(self):
        new_source = self.source + b"\n"
        raw = compile_table(
            new_source,
            rego_pin=pin(new_source),
            goals=list(GOALS),
            evaluate=lambda _, facts: fixture(self.source, facts),
        )
        record = deepcopy(self.record)
        record["table"].update(artifact=pin(raw), rego=pin(new_source))
        new = prepare_table(raw, record["table"])
        self.assertEqual(compare_tables(self.table, new)["groups"], [])
        stamp = offer_table(*self.args)
        with self.assertRaisesRegex(WireError, "table delivery differs"):
            verify_table(stamp, lambda: record, self.args[1], lambda _: new)
        with self.assertRaisesRegex(WireError, "prepared table differs"):
            decide_table(lambda: record, self.args[1], lambda _: self.table)

    def test_exact_groups_cover_each_changed_cell_once(self):
        rng = random.Random(47)
        sample = [prepare_table(self.store[ARTIFACTS["v2"]], binding("v2"))]
        for _ in range(12):
            lines = self.raw.splitlines()
            for i in range(4, 31):
                lines[i] = lines[i][:4] + bytes(rng.choices(b"SRUC", k=4))
            sample.append(checked(b"\n".join(lines) + b"\n", self.approved))
        for new in sample:
            report = compare_tables(self.table, new)
            counts = [0] * len(report["groups"])
            changed = answers = 0
            for values in product(VALUES, repeat=3):
                facts = dict(zip(FIELDS, values, strict=True))
                left, right = self.table.evaluate(facts), new.evaluate(facts)
                expected = {
                    goal: (left[goal], right[goal]) for goal in GOALS if left[goal] != right[goal]
                }
                changed += bool(expected)
                answers += len(expected)
                matches = {}
                for i, g in enumerate(report["groups"]):
                    if all(value in ("any", facts[k]) for k, value in g["when"].items()):
                        self.assertNotIn(g["goal"], matches)
                        matches[g["goal"]] = (g["before"], g["after"])
                        counts[i] += 1
                self.assertEqual(expected, matches)
            self.assertEqual(report["changed_rows"], changed)
            self.assertEqual(report["changed_answers"], answers)
            self.assertEqual(counts, [g["count"] for g in report["groups"]])
        report = compare_tables(self.table, sample[0])
        self.assertEqual([g["count"] for g in report["groups"]], [3] * 3)
        self.assertTrue(all(g["when"]["current"] == "any" for g in report["groups"]))

    def test_different_goal_order_is_not_the_same_schema(self):
        order = list(reversed(GOALS))
        raw = self.compile(fixture, order)
        with self.assertRaises(WireError):
            compare_tables(self.table, checked(raw, dict(self.approved, goals=order)))

    def test_reader_and_diff_commands_with_offline_files(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            auth, feed = path / "auth", path / "feed"
            auth.write_text(canonical(self.record))
            feed.write_text(canonical(self.case.feed))

            def call(*args, code=0, data=b""):
                p = subprocess.run(
                    [sys.executable, "-m", "premisewire", *args],
                    input=data,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(p.returncode, code, p.stderr)
                return p.stdout

            for v, digest in ARTIFACTS.items():
                (path / v).write_text(canonical(binding(v)))
                (path / (digest + ".pwt")).write_bytes(self.store[digest])
            old, new = [path / (digest + ".pwt") for digest in ARTIFACTS.values()]
            diff = (
                "table-diff",
                old,
                new,
                "--before-approval",
                path / "v1",
                "--after-approval",
                path / "v2",
            )
            self.assertEqual(json.loads(call(*diff))["changed_rows"], 9)
            args = (
                "observer",
                "table",
                feed,
                "--authority",
                auth,
                "--reviewer",
                self.record["reviewer"],
                "--case",
                self.record["case"],
                "--rules",
                path,
            )
            stamp = call(*args, "--stamp")
            self.assertEqual(stamp, offer_table(*self.args, rego=fixture))
            self.assertEqual(
                json.loads(call(*args, "--verify-stamp", "-", data=stamp)), decide_table(*self.args)
            )
            old.write_bytes(new.read_bytes())
            self.assertEqual(call(*diff, code=2), b"")
            self.assertEqual(call(*args, "--stamp", code=2), b"")
            auth.write_text('{"grant":"none"}')
            feed.unlink()
            self.assertEqual(json.loads(call(*args, code=1)), {"action": "deny"})

    def test_full_table_study(self):
        report = study()
        self.assertEqual(
            (report["histories"], report["rejected"], report["unchanged"]), (72, 72, 39)
        )
        self.assertEqual(sum(r["v1"] != r["v2"] for r in report["rows"]), 9)


@unittest.skipUnless(NODE, "requires Node")
class Peer(unittest.TestCase):
    def test_standalone_table_reader(self):
        subprocess.run(
            [NODE, "--test", "integrations/node/decision-table.test.mjs"],
            check=True,
            stdout=subprocess.PIPE,
            timeout=45,
        )

    def test_two_way_receipts_with_only_table_bytes_at_node(self):
        results = exchange()
        self.assertEqual(
            results,
            dict(
                engine="fixture",
                checked_per_direction=144,
                rejected_per_direction=72,
                unchanged_rejections_per_direction=39,
            ),
        )
