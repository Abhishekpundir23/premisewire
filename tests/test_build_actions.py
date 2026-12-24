"""Proposal validity, exact bytes and host freshness at the point of review."""

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import premisewire as pw
from examples.build_actions_demo import review
from examples.build_reopen_demo import create
from experiments.build_actions.cases import cases
from experiments.build_explanation.cases import stamp
from experiments.build_reopen.__main__ import inputs, raw
from experiments.build_reopen.policies import Host


class BuildActions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = list(cases())

    def setUp(self):
        self.case = deepcopy(self.fixtures[0]["case"])
        self.args = inputs(self.case)
        self.host = Host(self.case["trials"][0])
        self.opts = self.options(self.host)
        self.menu = pw.build_action_menu(*self.args, **self.opts)
        self.packet = raw(self.menu)
        self.host.reads = ""

    def options(self, host):
        return dict(expected=self.case["host"], bookmark=self.case["bookmark"], **host.callbacks())

    def test_missing_or_malformed_proposal_never_selects_host(self):
        for label in (None, [], {}, 0, True, b"A", "", "AB", "A\n", " A", "a", "Ａ", "G"):
            with self.subTest(label=label), self.assertRaises(pw.WireError):
                pw.check_build_action(self.packet, label, *self.args, **self.opts)
        self.assertEqual(self.host.reads, "")
        decision = pw.recommend_build_action(self.packet, *self.args, **self.opts)
        self.assertEqual(
            decision,
            dict(format="premisewire/build-action/1", action="keep", menu=stamp(self.menu)),
        )
        self.assertEqual(self.host.reads, "A1A2A1A")

    def test_host_selects_rotation_and_never_opens_a_desk_for_read(self):
        for rotation in (None, -1, False, 6, 0.0, "1"):
            with self.assertRaises(pw.WireError):
                pw.build_action_menu(*self.args, rotation=rotation, **self.opts)
        for rotation in range(6):
            menu = deepcopy(self.menu)
            order = menu["options"]
            menu["options"] = order[rotation:] + order[:rotation]
            with self.assertRaisesRegex(pw.WireError, "archive read"):
                pw.check_build_action(
                    raw(menu), "FEDCBA"[rotation], *self.args, rotation=rotation, **self.opts
                )
            if rotation:
                with self.assertRaises(pw.WireError):
                    pw.verify_build_action_menu(raw(menu), *self.args, rotation=0, **self.opts)
        self.assertEqual(self.host.reads, "")

    def test_reject_malformed_menu_before_consulting_authority(self):
        facts = self.menu["facts"]
        changed = [
            dict(self.menu, facts=dict(facts, **delta))
            for delta in (
                dict(jobs=True),
                dict(jobs=17),
                dict(verdict="pass"),
                dict(first=""),
                dict(second=False),
                dict(saved=None),
                dict(evidence={}),
                dict(status="other"),
                dict(extra=None),
            )
        ]
        changed.extend(
            [
                [],
                {},
                dict(self.menu, refresh="f" * 63),
                dict(self.menu, options=[]),
                dict(self.menu, format="test"),
                dict(self.menu, extra=1),
            ]
        )
        for data in (
            self.packet.decode(),
            bytearray(self.packet),
            b"",
            b" " * 4097,
            b"\xff",
            self.packet + b"\n",
            b'{"facts":{},' + self.packet[1:],
            *map(raw, changed),
        ):
            with self.subTest(data=data), self.assertRaises(pw.WireError):
                pw.check_build_action(data, "A", *self.args, **self.opts)
        self.assertEqual(self.host.reads, "")

    def test_check_exact_facts_and_digest_even_for_the_correct_letter(self):
        for change in (
            dict(refresh="0" * 64),
            dict(facts=dict(self.menu["facts"], jobs=4)),
            dict(facts=dict(self.menu["facts"], saved="uncertain")),
        ):
            host = Host(self.case["trials"][0])
            with self.assertRaises(pw.WireError):
                pw.check_build_action(
                    raw(dict(self.menu, **change)), "A", *self.args, **self.options(host)
                )
            self.assertEqual(host.reads, "A1A2A1A")

    def test_advice_requires_current_rows_and_authority(self):
        trials = {trial["name"]: trial for trial in self.case["trials"]}
        for event in (
            "first-correction",
            "withdraw-second",
            "generation",
            "reapproved",
            "target-3",
        ):
            host = Host(trials[event])
            with self.subTest(event=event), self.assertRaises(pw.WireError):
                pw.check_build_action(self.packet, "A", *self.args, **self.options(host))
            self.assertEqual(host.reads, trials[event]["reads"])

    def test_cannot_substitute_a_saved_packet_or_mutate_original_context(self):
        with self.assertRaises(pw.WireError):
            pw.verify_build_action_menu(
                self.packet, self.args[0] + b"\n", *self.args[1:], **self.opts
            )
        self.assertEqual(self.host.reads, "")
        lookup = self.opts["lookup"]

        def change(permission):
            self.opts["expected"]["required"].pop()
            return lookup(permission)

        self.opts["lookup"] = change
        with self.assertRaises(pw.WireError):
            pw.check_build_action(self.packet, "A", *self.args, **self.opts)
        self.assertEqual(self.host.reads, "A1")

    def test_select_all_actions_and_hold_on_no_first_relation(self):
        for sample in self.fixtures:
            c, trial = sample["case"], sample["trial"]
            opts = dict(expected=c["host"], bookmark=c["bookmark"])
            packet = raw(pw.build_action_menu(*inputs(c), **opts, **Host(trial).callbacks()))
            host = Host(trial)
            result = pw.recommend_build_action(packet, *inputs(c), **opts, **host.callbacks())
            self.assertEqual(result["action"], sample["gold"])
            self.assertEqual(host.reads, trial["reads"])

    def test_sqlite_does_not_consult_paths_or_callbacks_for_read(self):
        path, authority = Mock(), Mock()
        with self.assertRaisesRegex(pw.WireError, "archive read"):
            pw.check_build_action_journals(
                self.packet,
                "F",
                path,
                path,
                *self.args,
                authority=authority,
                expected=self.opts["expected"],
                bookmark=self.opts["bookmark"],
            )
        self.assertFalse(path.mock_calls)
        authority.assert_not_called()

    def test_sqlite_host_checks_fresh_and_obsolete_suggestions(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for scenario, gold, letter in (
            ("corrected", "replace", "B"),
            ("first", "plan", "D"),
            ("renewed", "keep", "A"),
            ("withdrawn-second", "hold", "E"),
            ("gap", "replace", "B"),
        ):
            directory = root / scenario
            create(directory, scenario)
            before = {f: f.read_bytes() for f in directory.glob("*.sqlite")}
            menu, result = review(directory)
            self.assertEqual(result["action"], gold)
            self.assertEqual(review(directory, proposal=letter), (menu, result))
            for proposal in (None, "F", "C"):
                with self.assertRaises(pw.WireError):
                    review(directory, proposal=proposal)
            with self.assertRaises(pw.WireError):
                review(directory, proposal=letter, stale=True)
            with self.assertRaises(pw.WireError):
                review(directory, stale=True)
            self.assertEqual(before, {f: f.read_bytes() for f in directory.glob("*.sqlite")})
