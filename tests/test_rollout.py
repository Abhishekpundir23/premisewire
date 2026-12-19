"""A review can outlive its policy. Its old receipt cannot."""

import json
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from experiments.rollout.peers import exchange
from experiments.rollout.scenarios import scenarios
from premisewire import WireError, canonical
from premisewire.decision_table import offer_table, prepare_table
from premisewire.observer import build_feed
from premisewire.rollout import MAX_REPORT, check_rollout, prepare_rollout, verify_rollout


def digest(domain, **row):
    return sha256(f"premisewire/{domain}/1\n{canonical(row)}\n".encode()).hexdigest()


def prepare(host, store):
    bindings = [host[k]["table"] for k in ("before", "after")]
    return prepare_rollout(*(prepare_table(store[b["artifact"]], b) for b in bindings))


class Rollout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = {t.key: t for t in scenarios() if t.key.startswith("b1-")}

    def setUp(self):
        self.trial = self.trials["b1-steady1-rule"]
        self.host = deepcopy(self.trial.host)
        self.args = self.inputs(self.trial, self.host)
        self.plan = prepare(self.host, self.trial.tables)

    @staticmethod
    def inputs(trial, host):
        return lambda: host, lambda: trial.feed, trial.tables.__getitem__, lambda: trial.stamp

    def test_hashes_bind_every_question_and_both_real_table_decisions(self):
        result = check_rollout(*self.args, plan=self.plan)
        self.assertEqual(result, verify_rollout(result, *self.args))
        self.assertFalse(result["evidence_changed"])
        target = self.host["after"]
        live = offer_table(lambda: target, *self.args[1:3])
        pair = dict(before=self.trial.stamp.hex(), after=live.hex())
        self.assertEqual(result["comparison"], digest("rollout", **pair, notes=self.host["notes"]))
        for note, row in zip(self.host["notes"], result["notes"], strict=True):
            if note["id"] in ("review", "release"):
                self.assertEqual(
                    row,
                    dict(
                        id=note["id"],
                        action="reopen",
                        changes=[dict(goal="review.required", before="refuted", after="supported")],
                    ),
                )
            else:
                self.assertEqual(
                    row,
                    dict(
                        id=note["id"],
                        action="renew",
                        changes=[],
                        receipt=digest("note-renewal", **pair, **note),
                    ),
                )
                self.assertNotIn(row["receipt"], pair.values())

    def test_source_edit_replaces_every_receipt_without_reopening(self):
        t = self.trials["b1-steady1-source"]
        args = self.inputs(t, t.host)
        report = check_rollout(*args, plan=prepare(t.host, t.tables))
        for row in report["notes"]:
            self.assertEqual(row["action"], "renew")
            self.assertNotEqual(row["receipt"], t.stamp.hex())
        with self.assertRaisesRegex(WireError, "prepared table differs"):
            check_rollout(*args, plan=self.plan)

    def test_changed_evidence_can_affect_goals_absent_from_policy_diff(self):
        t = self.trials["b1-recovered1-evidence"]
        host = deepcopy(t.host)
        goals = list(reversed(host["before"]["table"]["goals"]))
        host["notes"] = [dict(id="all", goals=goals)]
        args = self.inputs(t, host)
        report = check_rollout(*args, plan=self.plan)
        self.assertTrue(report["evidence_changed"])
        self.assertEqual(report, check_rollout(*args))
        changes = report["notes"][0]["changes"]
        self.assertEqual(
            [c["goal"] for c in changes], [g for g in goals if t.before[g] != t.after[g]]
        )
        self.assertIn(dict(goal="release.approved", before="supported", after="conflict"), changes)
        self.assertIn(dict(goal="citation.reusable", before="supported", after="refuted"), changes)

    def test_index_and_full_reader_agree_for_outages_gaps_and_conflicts(self):
        for t in self.trials.values():
            if t.scenario not in ("evidence", "rule"):
                continue
            with self.subTest(case=t.key):
                args = self.inputs(t, t.host)
                expected = check_rollout(*args)
                actual = check_rollout(*args, plan=self.plan)
                self.assertEqual(actual, expected)
                for row, note in zip(actual["notes"], t.host["notes"], strict=True):
                    wanted = [g for g in note["goals"] if t.before[g] != t.after[g]]
                    self.assertEqual([change["goal"] for change in row["changes"]], wanted)
                    self.assertEqual("receipt" in row, not wanted)

    def test_all_reopened_still_binds_subscription_when_changes_identical(self):
        self.host["notes"] = [dict(id="desk", goals=["review.required"])]
        first = check_rollout(*self.args)
        self.host["notes"][0]["goals"].append("release.approved")
        second = check_rollout(*self.args)
        self.assertEqual(first["notes"], second["notes"])
        self.assertNotEqual(first["comparison"], second["comparison"])
        with self.assertRaisesRegex(WireError, "rollout delivery differs"):
            verify_rollout(first, *self.args)

    def test_reject_report_substitution_and_type_confusion(self):
        row = check_rollout(*self.args)
        notes = row["notes"]
        edits = [
            None,
            {},
            dict(row, epoch=2.0),
            dict(row, evidence_changed=0),
            dict(row, extra="x"),
            dict(row, comparison="f" * 64),
            dict(row, notes=notes[:-1]),
            dict(row, notes=tuple(notes)),
            dict(row, notes=notes[::-1]),
            dict(row, notes=[*notes[:-1], notes[-2]]),
            dict(row, notes=[*notes[:-1], dict(notes[-1], receipt=notes[-2]["receipt"])]),
            dict(row, notes=[dict(notes[0], changes=[]), *notes[1:]]),
        ]
        for i, bad in enumerate(edits):
            with self.subTest(i=i), self.assertRaisesRegex(WireError, "rollout delivery differs"):
                verify_rollout(bad, *self.args)

    def test_both_pins_and_the_exact_previous_stamp_required(self):
        for bad in (
            b"",
            self.trial.stamp + b"x",
            bytearray(self.trial.stamp),
            b"x" * 32,
            offer_table(lambda: self.host["after"], *self.args[1:3]),
        ):
            with self.assertRaisesRegex(WireError, "table delivery differs"):
                check_rollout(*self.args[:3], lambda bad=bad: bad)
        for side, opposite in (("before", "after"), ("after", "before")):
            approved = self.host[side]["table"]
            other = self.host[opposite]["table"]["artifact"]
            wrong = prepare_table(self.trial.tables[approved["artifact"]], approved)
            for replacement in (b"x", wrong):
                store = dict(self.trial.tables)
                store[other] = replacement
                with self.assertRaises(WireError):
                    check_rollout(*self.args[:2], store.__getitem__, self.args[3], plan=self.plan)

    def test_prior_history_must_be_the_exact_prefix_even_with_valid_stamp(self):
        case = self.trial.feed["case"]
        samples = self.trial.feed["samples"]
        alternate = build_feed(case_id=case, samples=[samples[0], None])
        self.host["prior_revision"] = 2
        before = self.host["before"]
        before["expected"] = alternate["digest"]
        stamp = offer_table(lambda: before, lambda: alternate, self.args[2])
        never = Mock(side_effect=AssertionError("opened policy before validating history"))
        with self.assertRaisesRegex(WireError, "prefix"):
            check_rollout(*self.args[:2], never, lambda: stamp)
        self.host["prior_revision"] = len(samples) + 1
        with self.assertRaisesRegex(WireError, "prefix"):
            check_rollout(*self.args)
        changed = deepcopy(self.trial.feed)
        changed["samples"][0]["status"] = "refuted"
        with self.assertRaises(WireError):
            check_rollout(self.args[0], lambda: changed, never, self.args[3])

    def test_no_read_after_withdrawal_at_any_boundary(self):
        for gate in range(1, 7):
            for grant in ("none", "receipt", "status"):
                with self.subTest(gate=gate, grant=grant):
                    auth = Mock(side_effect=[self.host] * (gate - 1) + [{"grant": grant}])
                    feed, table, old = [Mock(side_effect=f) for f in self.args[1:]]
                    if gate == 6:
                        old = Mock(return_value=b"wrong")
                    self.assertEqual(
                        verify_rollout({}, auth, feed, table, old, plan=self.plan),
                        {"action": "deny"},
                    )
                    self.assertEqual(auth.call_count, gate)
                    self.assertEqual(
                        (feed.call_count, table.call_count, old.call_count),
                        (int(gate > 1), min(2, max(0, gate - 2)), int(gate > 4)),
                    )

    def test_mutation_during_load_and_permission_restoration(self):
        for mutation in (
            lambda h: h["notes"][1]["goals"].reverse(),
            lambda h: h["after"].update(epoch=6),
            lambda h: h["before"]["table"].update(rego="0" * 64),
            lambda h: h.update(prior_revision=1),
        ):
            local = deepcopy(self.host)

            def load(local=local, mutation=mutation):
                mutation(local)
                return self.trial.feed

            self.assertEqual(
                check_rollout(lambda local=local: local, load, *self.args[2:]), {"action": "deny"}
            )
        previous = check_rollout(*self.args)
        self.host["after"]["epoch"] += 1
        with self.assertRaisesRegex(WireError, "rollout delivery differs"):
            verify_rollout(previous, *self.args)

    def test_interrupted_load_has_no_partial_result_and_retries_from_start(self):
        first = self.trial.tables[self.host["before"]["table"]["artifact"]]
        loader = Mock(side_effect=[first, InterruptedError()])
        with self.assertRaises(InterruptedError):
            check_rollout(*self.args[:2], loader, self.args[3])
        report = check_rollout(*self.args)
        self.assertEqual(verify_rollout(report, *self.args, plan=self.plan), report)

    def test_malformed_approval_rejected_before_evidence(self):
        h = self.host
        invalid = [
            None,
            {},
            dict(h, extra=False),
            dict(h, grant=True),
            dict(h, before=dict(h["before"], grant="none")),
        ]
        for revision in (True, 1.0, 0, 257):
            invalid.append(dict(h, prior_revision=revision))
        for update in (
            dict(epoch=1),
            dict(case="other"),
            dict(reviewer="other"),
            dict(table=h["before"]["table"]),
            dict(opening=dict(h["after"]["opening"], digest="0" * 64)),
            dict(table=dict(h["after"]["table"], goals=h["after"]["table"]["goals"][::-1])),
        ):
            invalid.append(dict(h, after=dict(h["after"], **update)))
        note = h["notes"][0]
        for notes in (
            [],
            (),
            [note, note],
            [dict(note, id="Bad")],
            [dict(note, x=1)],
            [dict(note, goals=[])],
            [dict(note, goals=["unapproved"])],
            [dict(note, goals=note["goals"] * 2)],
            [dict(note, id=f"n{n}") for n in range(65)],
        ):
            invalid.append(dict(h, notes=notes))
        for i, bad in enumerate(invalid):
            with self.subTest(i=i), self.assertRaises(WireError):
                check_rollout(lambda bad=bad: bad, Mock(side_effect=AssertionError), *self.args[2:])

    def test_prepared_index_rejects_invalid_state(self):
        with self.assertRaises(WireError):
            check_rollout(*self.args, plan={})
        with self.assertRaises(AttributeError):
            self.plan._changes = ()
        with self.assertRaises(TypeError):
            self.plan.__setstate__([])
        with self.assertRaises(TypeError):
            deepcopy(self.plan)
        with self.assertRaises(WireError):
            self.plan.__init__(None, None)

    def test_maximum_note_and_goal_count_report_fits_cli(self):
        # Use long names and make all 2,048 selected answers change.
        goals = ["g" + str(n).zfill(63) for n in range(32)]
        self.host["notes"] = [dict(id="n" + str(n).zfill(47), goals=goals) for n in range(64)]
        files = {}
        for role, code in (("before", "S"), ("after", "R")):
            approval = self.host[role]["table"]
            header = self.trial.tables[approval["artifact"]].decode().splitlines()
            rows = [line[:4] + code * 32 for line in header[4:]]
            raw = ("\n".join([*header[:3], "goals " + " ".join(goals), *rows]) + "\n").encode()
            pin = sha256(raw).hexdigest()
            approval.update(artifact=pin, goals=goals)
            files[pin] = raw
        stamp = offer_table(lambda: self.host["before"], self.args[1], files.__getitem__)
        result = check_rollout(*self.args[:2], files.__getitem__, lambda: stamp)
        self.assertEqual(sum(len(n["changes"]) for n in result["notes"]), 2048)
        self.assertLess(len(canonical(result)), MAX_REPORT)
        self.assertLess(len(canonical(self.host)), 256 * 1024)

    def test_cli_verifies_same_report_and_denies_wrong_reviewer(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for key, raw in self.trial.tables.items():
                (root / (key + ".pwt")).write_bytes(raw)
            (root / "feed").write_text(canonical(self.trial.feed) + "\n")
            (root / "approval").write_text(canonical(self.host))
            (root / "prior").write_bytes(self.trial.stamp)
            base = [
                sys.executable,
                "-m",
                "premisewire",
                "observer",
                "rollout",
                str(root / "feed"),
                "--authority",
                str(root / "approval"),
                "--rules",
                temp,
                "--prior-stamp",
                str(root / "prior"),
                "--case",
                self.trial.feed["case"],
                "--reviewer",
            ]

            def call(*args):
                return subprocess.run([*base, *args], capture_output=True, timeout=15)

            made = call("release-desk")
            self.assertEqual(made.returncode, 0, made.stderr)
            self.assertEqual(json.loads(made.stdout), check_rollout(*self.args))
            report = root / "report"
            report.write_bytes(made.stdout)
            self.assertEqual(
                call("release-desk", "--verify-report", str(report)).stdout, made.stdout
            )
            report.write_bytes(b'{"action":"checked","action":"checked"}')
            bad = call("release-desk", "--verify-report", str(report))
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
            (root / "feed").unlink()
            denied = call("another", "--verify-report", str(report))
            self.assertEqual((denied.returncode, denied.stdout), (1, b'{"action":"deny"}\n'))

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_two_way_rollout_reports_and_late_withdrawals(self):
        result = exchange()
        self.assertEqual(result["reports_per_direction"], 216)
        self.assertEqual(result["reopened_per_direction"], 309)
        self.assertEqual(result["renewed_per_direction"], 555)
        self.assertEqual(result["obsolete_rejected_per_direction"], 216)
        self.assertEqual(result["withdrawn_per_direction"], 216)
