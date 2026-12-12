"""Contract checks for private review, snapshot binding and bounded reasoning."""

import copy
import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import (
    WireError,
    digest,
    load_packet,
    pack,
    packet,
    parse,
    receipt,
    review,
    verify,
)
from premisewire.studio import sample


def choice(reading, ref=None):
    return {"reading": reading, "ref": ref}


def report(rid, atom, reading="yes", ref=None):
    return {"id": rid, "atom": atom, "text": "Source " + rid, **choice(reading, ref)}


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.policy, self.events = parse(sample("visit"))
        self.proposal = json.loads(sample("visit", ".json"))

    def inspect(self, choices=None):
        first = review(self.policy, iter(self.events), self.proposal)
        if choices is None:
            return first
        decisions = {"review_id": first["review_id"], "choices": choices}
        return review(self.policy, self.events, self.proposal, decisions=decisions)

    def test_interacting_errors_and_conditional_withdrawal(self):
        before = copy.deepcopy(self.proposal)
        a = {"scheduler:1": choice("unclear")}
        b = {"scheduler:3": choice("withdraw", "report:scheduler:2")}
        for partial in ({}, a, b):
            r = self.inspect(partial)
            self.assertEqual(r["preview"], "supported")
            self.assertFalse(r["settled"])
            self.assertIsNone(r["change"])
        result = self.inspect(a | b)
        self.assertEqual(result["proposed"], "supported")
        self.assertEqual(result["preview"], "unknown")
        self.assertEqual(
            result["change"], {"reports": ["scheduler:1", "scheduler:3"], "minimum": True}
        )
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["possible"], ["unknown"])
        self.assertEqual(result["requires_assertion"], ["scheduler:2"])
        self.assertTrue(result["settled"])
        self.assertIsNone(result["next"])
        self.assertEqual(self.proposal, before)
        self.assertEqual(
            self.inspect(a | b | {"scheduler:2": choice("yes")})["requires_assertion"], []
        )
        invalid = self.inspect(a | b | {"scheduler:2": choice("unclear")})
        self.assertEqual(invalid["possible"], [])
        self.assertEqual(invalid["issues"][0]["id"], "scheduler:3")
        self.assertIsNone(invalid["preview"])
        self.assertFalse(invalid["settled"])

    def test_smallest_edit_set_and_search_limit(self):
        self.proposal.update(
            goal="tech.assigned",
            reports=[report(f"scheduler:{i}", "tech.assigned") for i in range(1, 11)],
        )
        answers = {r["id"]: choice("unclear") for r in self.proposal["reports"]}
        result = self.inspect(answers)
        self.assertEqual(result["preview"], "unknown")
        self.assertFalse(result["change"]["minimum"])
        self.assertEqual(result["change"]["reports"], list(answers))
        answers["scheduler:4"] = choice("no")
        answers["scheduler:2"] = choice("yes")
        result = self.inspect(answers)
        self.assertEqual(result["preview"], "conflict")
        self.assertEqual(result["change"], {"reports": ["scheduler:4"], "minimum": True})

    def test_unknown_cannot_be_silently_interpreted_as_no_claim(self):
        self.proposal["reports"] = [report("scheduler:7", "tech.assigned", "unresolved")]
        initial = self.inspect()
        self.assertIsNone(initial["proposed"])
        self.assertEqual(initial["next"], "scheduler:7")
        deferred = self.inspect({"scheduler:7": choice("unresolved")})
        self.assertEqual(deferred["unresolved"], ["scheduler:7"])
        self.assertIsNone(deferred["next"])
        self.assertIsNone(deferred["preview"])
        self.assertCountEqual(deferred["possible"], ["refuted", "unknown"])
        self.assertEqual(self.inspect({"scheduler:7": choice("unclear")})["possible"], ["unknown"])

    def test_no_export_or_mutation_even_when_preview_changes(self):
        self.policy, self.events = parse(sample("release"))
        self.events = list(self.events[:4])
        original = packet(self.policy, self.events)
        binary = pack(self.policy, self.events)
        saved = receipt(self.policy, self.events, "release.ready")
        self.proposal.update(
            goal="release.ready",
            digest=original["digest"],
            reports=[report("qa:1", "tests.pass", "withdraw", "event:qa:1")],
        )
        result = self.inspect({"qa:1": choice("withdraw", "event:qa:1")})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["preview"], "supported")
        self.assertEqual(result["target_text"], {"event:qa:1": self.events[-1].evidence})
        self.assertEqual(result["snapshot"], original["digest"])
        self.assertEqual(packet(self.policy, self.events), original)
        self.assertEqual(pack(self.policy, self.events), binary)
        self.assertEqual(receipt(self.policy, self.events, "release.ready"), saved)
        for data in (result, self.proposal):
            with self.assertRaises(WireError):
                load_packet(self.policy, self.events, data)
            with self.assertRaises(WireError):
                verify(self.policy, self.events, "release.ready", data)

    def test_bad_proposals_can_be_fixed_but_no_target_is_inferred(self):
        self.policy, self.events = parse(
            "wire 1 bin\nsource desk x y\nsource ops x\n"
            'desk:1 + x "X"\ndesk:2 + y "Y"\nops:1 + x "X"\ndesk:3 - desk:1 "Mistake"'
        )
        self.proposal.update(
            digest=digest(self.policy, self.events),
            goal="x",
            reports=[report("desk:1", "x"), report("desk:3", "x"), report("desk:4", "x")],
        )
        for ref in (
            None,
            "event:desk:1",
            "event:desk:2",
            "event:ops:1",
            "report:desk:4",
            "report:desk:3",
        ):
            with self.subTest(ref=ref):
                self.proposal["reports"][1].update(choice("withdraw", ref))
                r = self.inspect({"desk:3": choice("withdraw", "report:desk:1")})
                self.assertIsNone(r["proposed"])
                self.assertEqual(r["proposed_issues"][0]["id"], "desk:3")
                self.assertEqual(r["targets"]["desk:3"], ["report:desk:1"])
                self.assertEqual(r["preview"], "supported")
                self.assertFalse(r["issues"])

    def test_choices_bind_unchanged_snapshot_goal_text_order_and_reading(self):
        first = self.inspect()
        decisions = {"review_id": first["review_id"], "choices": {}}
        for field, value in (("reading", "no"), ("text", "Updated report"), ("id", "scheduler:9")):
            updated = copy.deepcopy(self.proposal)
            updated["reports"][2][field] = value
            with self.assertRaisesRegex(WireError, "review_id"):
                review(self.policy, self.events, updated, decisions=decisions)
        with self.assertRaisesRegex(WireError, "review_id"):
            review(
                self.policy,
                self.events,
                self.proposal | {"goal": "shelf.stock"},
                decisions=decisions,
            )
        rows = self.proposal["reports"]
        with self.assertRaisesRegex(WireError, "review_id"):
            review(
                self.policy,
                self.events,
                self.proposal | {"reports": [rows[-1], *rows[:-1]]},
                decisions=decisions,
            )
        changed = parse(sample("visit") + '\ndepot:1 + shelf.stock "Counted"')
        with self.assertRaisesRegex(WireError, "digest"):
            review(*changed, self.proposal)
        with self.assertRaisesRegex(WireError, "divergent"):
            review(changed[0], changed[1] * 2, self.proposal)

    def test_malformed_documents(self):
        for update in (
            {"format": "premisewire/1"},
            {"goal": None},
            {"goal": "!shelf.stock"},
            {"extra": True},
            {"reports": []},
            {"reports": {}},
            {"reports": [None] * 33},
        ):
            with self.subTest(update=update), self.assertRaises(WireError):
                review(self.policy, self.events, self.proposal | update)
        row = self.proposal["reports"][0]
        for update in (
            {"id": "depot:1"},
            {"id": "scheduler:0"},
            {"atom": "visit.ready"},
            {"id": "scheduler:01"},
            {"id": 123},
            {"atom": []},
            {"text": " "},
            {"text": False},
            {"text": "a" * 513},
            {"text": "a\u202eb"},
            {"reading": "maybe"},
            {"reading": True},
            {"ref": "event:depot:1"},
            {"other": 1},
            choice("withdraw", "scheduler:1"),
        ):
            with self.subTest(update=update), self.assertRaises(WireError):
                review(self.policy, self.events, self.proposal | {"reports": [row | update]})
        for choices in (
            {"other:1": choice("yes")},
            {"scheduler:2": None},
            {"scheduler:2": {"reading": "yes"}},
            {"scheduler:3": choice("no", "report:scheduler:1")},
            [],
        ):
            with self.subTest(choices=choices), self.assertRaises(WireError):
                self.inspect(choices)
        with self.assertRaisesRegex(WireError, "increase"):
            review(self.policy, self.events, self.proposal | {"reports": [row, row]})

    def test_bounded_mode_and_switch_to_exact(self):
        atoms = [f"x{i}" for i in range(9)]
        self.policy, self.events = parse(
            "wire 1 many\nsource field "
            + " ".join(atoms)
            + "\nrule all ready <- "
            + " & ".join(atoms)
            + "\nrule bad !ready <- !x0"
        )
        self.proposal.update(
            digest=digest(self.policy, self.events),
            goal="ready",
            reports=[report(f"field:{i}", a) for i, a in enumerate(atoms, 1)],
        )
        r = self.inspect()
        self.assertEqual(r["mode"], "bounded")
        # A conflict between these paths is actually impossible because of
        # their opposite x0 requirements. Only the exact path can see this.
        self.assertCountEqual(r["possible"], ["supported", "refuted", "unknown", "conflict"])
        narrowed = self.inspect({"field:9": choice("yes")})
        self.assertEqual(narrowed["mode"], "exact")
        self.assertCountEqual(narrowed["possible"], ["supported", "refuted", "unknown"])
        self.assertEqual(narrowed["next"], "field:1")
        self.proposal["reports"].append(report("field:10", "x8"))
        self.proposal["reports"].append(report("field:11", "x7"))
        self.proposal["reports"].append(report("field:12", "x6"))
        self.proposal["reports"].append(report("field:13", "x5"))
        fixed = self.inspect({"field:1": choice("no")})
        self.assertEqual(fixed["mode"], "bounded")
        self.assertEqual(fixed["possible"], ["refuted"])

    def test_bounds_enclose_exact_on_shared_paths(self):
        for answers in itertools.product([None, "yes", "no", "unclear"], repeat=4):
            choices = {
                r["id"]: choice(a)
                for r, a in zip(self.proposal["reports"], answers, strict=True)
                if a
            }
            exact = self.inspect(choices)
            with patch("premisewire._review_solver._WORLD_LIMIT", 0):
                bounded = self.inspect(choices)
            self.assertLessEqual(set(exact["possible"]), set(bounded["possible"]))


class ReviewCLITest(unittest.TestCase):
    def test_example_choices_step_and_strict_json(self):
        def cli(*args, data=None, code=0):
            out = subprocess.run(
                [sys.executable, "-m", "premisewire", *args],
                input=data,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(out.returncode, code, out.stderr)
            self.assertNotIn("Traceback", out.stderr)
            return out.stdout

        with TemporaryDirectory() as folder:
            base, draft = Path(folder) / "base.pw", Path(folder) / "draft.json"
            base.write_text(cli("example", "visit"), encoding="utf-8")
            original = cli("example", "visit", "--proposal")
            draft.write_text(original, encoding="utf-8")
            args = ("review", base, draft)
            first = json.loads(cli(*args))
            choices = {
                "scheduler:1": choice("unclear"),
                "scheduler:3": choice("withdraw", "report:scheduler:2"),
            }
            edit = json.dumps({"review_id": first["review_id"], "choices": choices})
            self.assertEqual(
                json.loads(cli(*args, "--decisions", "-", data=edit))["preview"], "unknown"
            )
            cli(*args, "--decisions", "-", data="null", code=2)
            cli("review", base, "-", data='{"a":1,"a":2}', code=2)
            sample_edits = Path(__file__).resolve().parents[1] / "examples" / "visit-choices.json"
            checked = json.loads(cli(*args, "--decisions", sample_edits))
            self.assertEqual(checked["requires_assertion"], [])
            self.assertEqual(checked["possible"], ["unknown"])
            self.assertEqual(checked["pending"], ["depot:1"])
            self.assertEqual(draft.read_text(encoding="utf-8"), original)
            base.write_text(sample("visit") + '\ndepot:1 + shelf.stock "Counted"', encoding="utf-8")
            cli(*args, code=2)
            self.assertEqual(json.loads(cli(*args, "--step", "0")), first)
