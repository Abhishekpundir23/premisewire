"""Visible commits, missing coverage and hypothetical intermediate decisions."""

import copy
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

from premisewire import (
    WireError,
    canonical,
    digest,
    parse,
    trace_visibility,
    verify_visibility,
)
from premisewire.cli import main

BASE = """wire 1 service
source depot stock
source truck stock
source tech assigned note
rule ready visit <- stock & assigned
rule missing !visit <- !stock
"""
OPEN = 'depot:1 + stock "In storage."\ntech:1 + assigned "Assigned."\n'
DISPUTE = 'truck:1 + !stock "Not available."\n'
RETRACT = 'truck:2 - truck:1 "Mistaken."\n'
ROOT = Path(__file__).resolve().parents[1] / "examples" / "visibility"


def doc(body=""):
    return parse(BASE + body)


def group(*ids, kind="commit"):
    return dict(kind=kind, events=list(ids))


def run(before, after, *groups, goal="visit"):
    return trace_visibility(before, after, goal, boundaries=list(groups))


class VisibilityTest(unittest.TestCase):
    def test_same_evidence_three_distinct_answers(self):
        old, new = doc(OPEN), doc(OPEN + DISPUTE + RETRACT)
        separate = run(old, new, group("truck:1"), group("truck:2"), goal="stock")
        combined = run(old, new, group("truck:1", "truck:2"), goal="stock")
        missing = run(old, new, group("truck:1", "truck:2", kind="gap"), goal="stock")
        for result, answer in ((separate, "yes"), (combined, "no"), (missing, "unknown")):
            self.assertEqual(result["before_snapshot"], digest(*old))
            self.assertEqual(result["after_snapshot"], digest(*new))
            self.assertEqual(result["before"], result["after"])
            self.assertFalse(result["evidence_changed"])
            for key in ("conflict", "changed", "returned"):
                self.assertEqual(result["findings"][key], answer)
        self.assertTrue(combined["complete"])
        self.assertFalse(missing["complete"])
        self.assertEqual(combined["steps"][0]["interior"], ["conflict"])
        self.assertEqual(combined["steps"][0]["change"], "none")
        self.assertEqual(separate["steps"][0]["snapshot"], digest(*doc(OPEN + DISPUTE)))
        self.assertEqual(separate["steps"][0]["interior"], [])
        self.assertNotIn("In storage", canonical(separate))

    def test_a_disputed_premise_can_make_the_goal_unknown(self):
        result = run(doc(OPEN), doc(OPEN + DISPUTE + RETRACT), group("truck:1", "truck:2"))
        self.assertEqual(result["steps"][0]["interior"], ["unknown"])
        self.assertEqual(set(result["findings"].values()), {"no"})

    def test_cancellation_inside_group_is_not_replacement(self):
        old = doc(OPEN)
        outcomes = []
        for n in (1, 2):
            new = doc(OPEN + f'depot:2 + stock "Backup."\ndepot:3 - depot:{n} "Withdraw."')
            r = run(old, new, group("depot:2", "depot:3"))
            self.assertEqual(r["evidence_changed"], n == 1)
            self.assertEqual(r["findings"]["evidence_only"], "yes" if n == 1 else "no")
            self.assertEqual(r["steps"][0]["interior"], ["supported"])
            outcomes.append(r["steps"][0]["change"])
        self.assertEqual(outcomes, ["evidence", "none"])

    def test_gap_never_confirms_evidence_only_on_its_own(self):
        new = doc(OPEN + 'depot:2 + stock "Second."')
        r = run(doc(OPEN), new, group("depot:2", kind="gap"))
        self.assertEqual(r["steps"][0]["change"], "evidence")
        self.assertEqual(set(r["findings"].values()), {"unknown"})
        r = run(doc(), new, group("depot:1", kind="gap"), group("tech:1"), group("depot:2"))
        self.assertEqual(
            r["findings"],
            dict(changed="yes", conflict="unknown", returned="unknown", evidence_only="yes"),
        )

    def test_gap_does_not_hide_a_demonstrated_return(self):
        old, new = doc(OPEN), doc(OPEN + DISPUTE + RETRACT)
        r = run(old, new, group("truck:1", kind="gap"), group("truck:2", kind="gap"), goal="stock")
        self.assertFalse(r["complete"])
        self.assertEqual(
            r["findings"],
            dict(changed="yes", conflict="yes", returned="yes", evidence_only="unknown"),
        )

    def test_opening_conflict_no_new_events_and_shared_iterator(self):
        policy, events = doc(OPEN + DISPUTE)
        it = iter(events)
        r = run((policy, it), (policy, it), goal="stock")
        self.assertTrue(r["complete"])
        self.assertEqual(r["findings"]["conflict"], "yes")
        self.assertEqual((r["steps"], r["events"]), ([], 0))

    def test_alternate_proof_and_unrelated_events(self):
        new = doc(OPEN + 'truck:1 + stock "Van."\ntech:2 + note "Text."')
        r = run(doc(OPEN), new, group("truck:1"), group("tech:2"))
        self.assertEqual([s["change"] for s in r["steps"]], ["evidence", "none"])
        self.assertTrue(r["evidence_changed"])
        self.assertEqual(r["findings"]["changed"], "no")

    def test_cross_writer_order_inside_commit_does_not_matter(self):
        a, b = doc(), doc(OPEN + DISPUTE)
        r = run(a, b, group("truck:1", "tech:1", "depot:1"))
        self.assertEqual(r, run(a, b, group("depot:1", "truck:1", "tech:1")))
        self.assertEqual(r["steps"][0]["events"], ["depot:1", "tech:1", "truck:1"])
        self.assertEqual(r["steps"][0]["interior"], ["refuted", "supported", "unknown"])
        self.assertEqual(r["after"], "unknown")
        self.assertEqual(r["findings"]["returned"], "no")

    def test_numeric_sequence_inside_group(self):
        new = doc("".join(f'depot:{i} + stock "On hand."\n' for i in range(1, 13)))
        ids = [e.id for e in new[1]]
        self.assertEqual(run(doc(), new, group(*ids))["steps"][0]["events"], ids)
        with self.assertRaises(WireError):
            run(doc(), new, group(*sorted(ids)))

    def test_oversize_and_cumulative_budget_only_suppress_interiors(self):
        names = [f"i{i}" for i in range(13)]
        source = "wire 1 controls\n" + "".join(f"source {n} x\n" for n in names)
        groups = []
        body = ""
        # Skip 8190 positions, spend 4094 twice, skip 6, spend 2 twice.
        for seq, width in enumerate((13, 12, 12, 3, 2, 2, 1), 1):
            ids = [f"{name}:{seq}" for name in names[:width]]
            groups.append(group(*ids))
            body += "".join(f'{key} + x "Yes."\n' for key in ids)
        r = trace_visibility(parse(source), parse(source + body), "x", boundaries=groups)
        self.assertEqual(
            [s["interior"] for s in r["steps"]],
            [None, ["supported"], ["supported"], None, ["supported"], ["supported"], []],
        )
        self.assertTrue(r["complete"])
        self.assertEqual(r["after"], "supported")
        self.assertEqual(r["findings"]["evidence_only"], "yes")

    def test_reject_invalid_groups_forks_and_unknown_goal(self):
        a, b = doc(OPEN), doc(OPEN + DISPUTE + RETRACT)
        for value in (
            None,
            (),
            "x",
            {},
            [],
            [{}],
            [group()],
            [group("truck:2", "truck:1")],
            [group("truck:1", "truck:1")],
            [group("truck:1")],
            [group("depot:1", "truck:2")],
            [group("truck:1", "truck:2", kind="uncertain")],
            [dict(group("truck:1", "truck:2"), extra=True)],
            [dict(kind="commit", events="truck:1")],
            [group({}, "truck:2")],
            [group("truck:2"), group("truck:1")],
        ):
            with self.subTest(value=value), self.assertRaises(WireError):
                trace_visibility(a, b, "stock", boundaries=value)
        for x, y, goal in [
            (doc(OPEN.replace("storage", "stockroom")), b, "stock"),
            (b, a, "stock"),
            (a, b, "!stock"),
            (a, b, "missing"),
        ]:
            with self.assertRaises(WireError):
                run(x, y, group("truck:1", "truck:2"), goal=goal)

    def test_independent_inputs_and_all_fields_are_checked(self):
        old, new = doc(OPEN), doc(OPEN + DISPUTE + RETRACT)
        groups = [group("truck:1", "truck:2")]
        report = run(old, new, *groups, goal="stock")

        def check(value):
            return verify_visibility(old, new, "stock", value, boundaries=groups)

        checked = check(report)
        self.assertEqual(checked, report)
        self.assertIsNot(checked, report)
        for bad in (
            None,
            dict(report, complete=1),
            dict(report, events=2.0),
            dict(report, after_snapshot=report["before_snapshot"]),
            dict(report, extra=None),
            run(old, new, group("truck:1"), group("truck:2"), goal="stock"),
            run(old, new, *groups, goal="visit"),
        ):
            with self.assertRaises(WireError):
                check(bad)
        for key, value in [
            ("interior", []),
            ("snapshot", "a" * 64),
            ("kind", "gap"),
            ("status", "unknown"),
            ("change", "verdict"),
        ]:
            forged = copy.deepcopy(report)
            forged["steps"][0][key] = value
            with self.assertRaises(WireError):
                check(forged)


class VisibilityCommands(unittest.TestCase):
    args = [str(ROOT / "before.pw"), str(ROOT / "after.pw"), "meeting.ready"]

    def invoke(self, args, stdin="", code=0):
        out, err = StringIO(), StringIO()
        with patch("sys.stdin") as source, redirect_stdout(out), redirect_stderr(err):
            source.buffer = BytesIO(stdin.encode())
            status = main(args)
        self.assertEqual(status, code, err.getvalue())
        if code:
            self.assertEqual(out.getvalue(), "")
            self.assertIn("premisewire:", err.getvalue())
        else:
            self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_replay_three_modes_and_reject_wrong_grouping(self):
        for mode, answer in [("separate", "yes"), ("together", "no"), ("gap", "unknown")]:
            groups = ROOT / f"{mode}.json"
            data = self.invoke(["visibility", *self.args, "-"], groups.read_text())
            self.assertEqual(json.loads(data)["findings"]["conflict"], answer)
            self.assertEqual(
                self.invoke(["verify-visibility", *self.args, str(groups), "-"], data), data
            )
        self.invoke(["verify-visibility", *self.args, str(ROOT / "separate.json"), "-"], data, 2)

    def test_duplicate_fields_and_shared_stdin_are_rejected(self):
        self.invoke(
            ["visibility", *self.args, "-"], '[{"kind":"gap","kind":"commit","events":[]}]', 2
        )
        self.invoke(["verify-visibility", *self.args, "-", "-"], code=2)
        self.invoke(["visibility", "-", "-", "visit", "data"], code=2)
