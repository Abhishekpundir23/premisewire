"""Regression checks for semantic alignment, strict contexts and hostile messages."""

import shutil
import unittest
from dataclasses import replace
from hashlib import sha256

from experiments.journal_comparison import study
from experiments.journal_comparison.cases import cases
from premisewire import (
    Journal,
    WireError,
    canonical,
    compare_journals,
    parse,
    receipt,
    render_comparison,
    verify_comparison,
)
from premisewire.journal_comparison import MAX_COMPARISON


def desk(policy, events, name="desk", *, together=False):
    groups = [dict(kind="commit", events=[e.id]) for e in events]
    if together and groups:
        groups = [dict(kind="commit", events=[e.id for e in events])]
    return Journal(policy, name, events, boundaries=groups)


def pins(left, right):
    return dict(left_target=left.pin, right_target=right.pin)


class JournalComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = {c.name: c for c in cases()}

    def test_reference_and_closing_receipts(self):
        for case in self.pairs.values():
            left, right = case.left, case.right
            with self.subTest(case=case.name):
                r = compare_journals(left, right, case.goal, **pins(left, right))
                self.assertEqual({k: r[k] for k in case.expected}, case.expected)
                for name, side in (("left", left), ("right", right)):
                    doc = receipt(case.policy, side.events, case.goal)
                    self.assertEqual(
                        r[name]["receipt"], sha256(canonical(doc).encode()).hexdigest()
                    )
                    self.assertEqual(r[name]["after"], doc["status"])
                    self.assertEqual(r[name]["events"], len(side.events))
                    self.assertEqual(r[name]["steps"], len(side.boundaries))
                    for e in side.events:
                        self.assertNotIn(e.evidence, canonical(r))

    def test_same_receiver_is_not_the_same_history(self):
        c = self.pairs["visible_recovery"]
        a = c.left
        b = Journal(c.policy, a.receiver, c.right.events, boundaries=c.right.boundaries)
        self.assertEqual(a.snapshot, b.snapshot)
        self.assertNotEqual(a.pin, b.pin)
        args = (a, b, c.goal)
        ctx = pins(a, b)
        r = compare_journals(*args, **ctx)
        packet = canonical(r).encode()
        self.assertEqual(r["verdict"]["result"], "different")
        self.assertEqual(r["left"]["receipt"], r["right"]["receipt"])
        with self.assertRaises(WireError):
            verify_comparison(packet, b, a, c.goal, **pins(b, a))
        with self.assertRaises(WireError):
            compare_journals(*args, **pins(b, a))
        text = render_comparison(packet, *args, **ctx)
        self.assertIn("Left save 2", text)
        self.assertNotIn("Approved checkout", text)
        self.assertIn("Right has no corresponding recorded change", text)

    def test_ignored_changes_do_not_mask_a_fork_or_invent_a_verdict(self):
        def history(word):
            p, events = parse(f"""wire 1 review
source feed noise active
feed:1 + noise "Private {word}"
feed:2 + active "The same fact."
feed:3 + !active "A dispute."
""")
            return desk(p, events)

        a, b = history("left"), history("right")
        r = compare_journals(a, b, "active", **pins(a, b))
        self.assertEqual(r["records"]["forks"], dict(count=3, first="feed:1"))
        self.assertIsNone(r["publication"])
        self.assertEqual(r["left"]["after"], "conflict")
        self.assertEqual(r["evidence"], dict(result="same", first=None))
        self.assertEqual(r["verdict"], r["evidence"])
        r = compare_journals(a, b, "noise", **pins(a, b))
        self.assertEqual(r["evidence"]["first"]["left"]["at"], 1)
        self.assertEqual(r["verdict"]["result"], "same")

    def test_no_hidden_state_aliases_between_witnesses_or_calls(self):
        c = self.pairs["missing_correction"]
        args = c.left, c.right, c.goal
        ctx = pins(c.left, c.right)
        r = compare_journals(*args, **ctx)
        data = canonical(r).encode()
        returned = verify_comparison(data, *args, **ctx)
        returned["publication"]["left"]["events"].clear()
        returned["verdict"]["first"]["left"]["withdrawn"].clear()
        self.assertTrue(returned["evidence"]["first"]["left"]["withdrawn"])
        self.assertEqual(verify_comparison(data, *args, **ctx), r)

    def test_two_empty_journals_and_first_publication_on_one_side(self):
        c = self.pairs["visible_recovery"]
        empty = Journal(c.policy, c.left.receiver)
        r = compare_journals(empty, empty, c.goal, **pins(empty, empty))
        self.assertIsNone(r["publication"])
        self.assertEqual(r["evidence"], dict(first=None, result="same"))
        self.assertEqual(r["left"]["after"], "unknown")
        r = compare_journals(empty, c.right, c.goal, **pins(empty, c.right))
        self.assertIsNone(r["publication"]["left"])
        self.assertEqual(r["verdict"]["first"]["index"], 1)
        self.assertIsNone(r["verdict"]["first"]["left"])

    def test_only_exact_bytes_from_host_context_are_accepted(self):
        c = self.pairs["gap_vs_recovery"]
        args = c.left, c.right, c.goal
        ctx = pins(c.left, c.right)
        data = canonical(compare_journals(*args, **ctx)).encode()
        for bad in (
            None,
            bytearray(data),
            data + b"\n",
            data[1:],
            b"x" * (MAX_COMPARISON + 1),
            data.replace(b"uncertain", b"same"),
            data.replace(b"runner:3", b"runner:7"),
        ):
            with self.assertRaises(WireError):
                verify_comparison(bad, *args, **ctx)
        for key in ctx:
            for invalid in (None, c.left.snapshot, c.left.pins[0], True):
                with self.assertRaises(WireError):
                    compare_journals(*args, **{**ctx, key: invalid})
        for goal in ("!release.ready", "other", None, []):
            with self.assertRaises(WireError):
                compare_journals(c.left, c.right, goal, **ctx)
        with self.assertRaises(WireError):
            verify_comparison(data, c.left, c.right, "approved", **ctx)
        alien = Journal(replace(c.policy, name="other"), "release")
        with self.assertRaises(WireError):
            compare_journals(c.left, alien, c.goal, **pins(c.left, alien))
        with self.assertRaises(WireError):
            compare_journals(object(), c.right, c.goal, **ctx)

    def test_large_atomic_publication_compared_with_empty_desk(self):
        name = "s" * 48
        p, events = parse(
            f"wire 1 many\nsource {name} value\n"
            + "".join(f'{name}:{n} + value "Duplex {n}"\n' for n in range(1, 2049))
        )
        a, b = desk(p, events, together=True), desk(p, [])
        ctx = pins(a, b)
        r = compare_journals(a, b, "value", **ctx)
        self.assertEqual(len(r["verdict"]["first"]["left"]["added"]), 2048)
        data = canonical(r).encode()
        self.assertLessEqual(len(data), MAX_COMPARISON)
        self.assertEqual(verify_comparison(data, a, b, "value", **ctx), r)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_both_readers_reject_every_altered_comparison(self):
        report = study()
        self.assertEqual(report["histories"], 32)
        self.assertEqual(report["refusals"], 603)
        self.assertEqual(report["methods"]["verdict"]["inventory"]["false_alarm"], 10)
        self.assertEqual(report["methods"]["evidence"]["closing"]["false_match"], 7)
        self.assertEqual(report["references"], 128)
        self.assertEqual(
            report["digest"], "c21e21e614a0d9cfe46985909cafdcaf743d49ddd6fed487e4fd597fd14314f6"
        )
