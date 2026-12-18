"""Optional model spacing must not change the identity, evidence or grant checks."""

import json
import subprocess
import sys
import unittest

from experiments.ref_copy.corpus import cases, desk
from experiments.ref_copy.spacing import replay
from experiments.ref_copy.study import MODELS, PACKAGES, fingerprint, schedule
from premisewire import WireError, canonical
from premisewire.review_desk import ReviewDesk
from premisewire.review_draft import resolve_model_refs
from premisewire.review_refs import MAX_DRAFT, resolve_review_refs


class ModelDraft(unittest.TestCase):
    def setUp(self):
        self.case, self.host = self.enterContext(desk(4))
        self.slots = [self.case.slot(0), self.case.slot(1)]
        self.pretty = json.dumps(self.case.refs, indent=2)

    def test_formatting_is_optional_and_limited(self):
        for draft in (
            self.pretty,
            "\r\n\t " + self.pretty.replace(",", "\t,\n") + "\r\n",
            self.pretty.encode().ljust(MAX_DRAFT),
        ):
            self.assertEqual(resolve_model_refs(draft, self.slots, **self.host), self.case.values)
            with self.assertRaises(WireError):
                resolve_review_refs(draft, self.slots, **self.host)

    def test_strings_envelopes_and_order_are_never_repaired(self):
        for draft in (
            self.pretty.replace("r1.", "r1. "),
            self.pretty.replace("r1.", r"\u00721."),
            self.pretty.replace("r1.", "r2."),
            self.pretty + "\v",
            self.pretty + "\u00a0",
            self.pretty + "\ufeff",
            "Draft\n" + self.pretty,
            self.pretty + "\n[]",
            self.pretty.encode().ljust(MAX_DRAFT + 1),
            self.pretty.encode() + b"\xff",
            json.dumps(self.case.refs[::-1], indent=2),
            canonical({"references": self.case.refs}),
            "[]",
            "[null]",
            "[false]",
            "[[]]",
            None,
        ):
            with self.subTest(draft=str(draft)[:32]), self.assertRaises(WireError):
                resolve_model_refs(draft, self.slots, **self.host)

    def test_a_correct_format_cannot_revive_a_ticket(self):
        (row,) = json.loads(self.host["pending"].read_bytes())
        ReviewDesk(self.host["database"]).confirm(
            case_id=self.host["case_id"],
            reviewer="mira",
            shown=[dict(id=row["id"], ticket=row["ticket"])],
        )
        with self.assertRaises(WireError):
            resolve_model_refs(self.pretty, self.slots, **self.host)

    def test_command_keeps_strict_default(self):
        slots = self.host["feed"].with_name("slots.json")
        slots.write_text(canonical(self.slots))
        args = [
            sys.executable,
            "-m",
            "premisewire",
            "observer",
            "resolve-refs",
            self.host["feed"],
            "--draft",
            "-",
            "--slots",
            slots,
        ]
        for key in ("case_id", "reviewer", "database", "packets", "pending", "expected"):
            args.extend(["--case" if key == "case_id" else "--" + key, self.host[key]])
        for extra in ([], ["--model-json"]):
            proc = subprocess.run(
                [*args, *extra], capture_output=True, input=self.pretty.encode(), timeout=20
            )
            if extra:
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout), self.case.values)
            else:
                self.assertEqual(proc.returncode, 2)
                self.assertFalse(proc.stdout)

    def test_replay_is_separate_and_only_credits_correct_arrays(self):
        records = cases()
        rows = []
        for task in schedule(records):
            index = task.target if task.case.block != 7 else 1 - task.target
            reply = json.dumps(json.loads(task.payload(index)), indent=2)
            rows.append([task.key, reply, 85, 12, "stop"])
        result = replay(
            dict(
                study=fingerprint(records),
                model=MODELS["1.7B"],
                packages=PACKAGES,
                predictions=rows,
            )
        )
        self.assertEqual(len(result["added"]), 84)
        for arm in result["heldout"].values():
            self.assertEqual(arm, dict(trials=24, strict=0, delivered=20, both=10))
