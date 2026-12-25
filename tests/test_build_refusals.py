"""The receiving host owns both the decision to explain and the displayed text."""

import shutil
import unittest
from copy import deepcopy
from unittest.mock import Mock

import premisewire as pw
from experiments.build_actions.__main__ import renew
from experiments.build_explanation.cases import stamp
from experiments.build_refusals.__main__ import crosscheck
from experiments.build_refusals.cases import cases
from experiments.build_refusals.policies import Review
from experiments.build_reopen.__main__ import raw
from experiments.build_reopen.policies import Host


class RefusalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = list(cases())

    def setUp(self):
        self.review = Review(deepcopy(self.samples[0]), 0)
        self.data = self.review.data
        self.args = self.review.args
        self.trials = {t["name"]: t for t in self.review.item["case"]["trials"]}
        self.host = Host(self.review.live)
        self.options = dict(self.review.options, **self.host.callbacks())
        self.report = self.review.call(pw.explain_build_refusal, self.data, "B")
        self.packet = raw(self.report)

    def check(self, packet, letter="B"):
        return pw.verify_build_refusal(packet, self.data, letter, *self.args, **self.options)

    def test_detailed_report_binds_one_wrong_letter_without_copying_the_result(self):
        self.assertEqual(
            self.report,
            dict(
                format="premisewire/build-refusal/1",
                reason="unchanged",
                next="keep",
                binding=stamp(dict(menu=stamp(self.review.menu), proposal="B")),
            ),
        )
        self.assertEqual(
            self.check(self.packet),
            "Both answers are still current. Keep the checked comparison, including any uncertainty.",
        )
        self.assertEqual(self.host.reads, "A1A2A1A")
        with self.assertRaises(pw.WireError):
            self.check(self.packet, "C")
        with self.assertRaises(pw.WireError):
            self.check(raw(dict(self.report, binding="0" * 64)))
        with self.assertRaises(pw.WireError):
            self.check(raw(dict(self.report, reason="settled", next="first")))

    def test_decline_an_explanation_for_an_accepted_choice(self):
        for item in (s for s in self.samples if not s["stale"]):
            review = Review(item, 3)
            letter = next(k for k, v in review.order.items() if v == item["gold"])
            with self.subTest(item=item["name"]):
                review.call(pw.explain_build_refusal, review.data, letter, reject=True)
                review.call(pw.verify_build_refusal, self.packet, review.data, letter, reject=True)

    def test_malformed_reports_fail_before_reading_a_record(self):
        wrong = [
            dict(self.report, extra="secret"),
            dict(self.report, next="read"),
            dict(self.report, binding="A" * 64),
            dict(self.report, format="unrecognized"),
            dict(self.report, reason={}),
            dict(self.report, reason="refresh", next="review"),
            {k: v for k, v in self.report.items() if k != "binding"},
        ]
        for data in [
            b"",
            None,
            self.packet.decode(),
            bytearray(self.packet),
            b" " * 1025,
            b'{"next":"keep",' + self.packet[1:],
            self.packet + b"\n",
            b"{}",
            b"\xff",
            b"[]",
            *map(raw, wrong),
        ]:
            with self.subTest(data=data), self.assertRaises(pw.WireError):
                self.check(data)
        self.assertEqual(self.host.reads, "")

    def test_malformed_proposals_and_reads_cannot_trigger_archive_access(self):
        for rotation in range(6):
            review = Review(self.review.item, rotation)
            read = next(k for k, v in review.order.items() if v == "read")
            for letter in (read, None, "a", "A\n", "Ａ", "A read", "", False, ["F"]):
                reason, step = ("forbidden", "stop") if letter == read else ("invalid", "retry")
                report = review.call(pw.explain_build_refusal, review.data, letter, static=True)
                self.assertEqual(
                    report, dict(format="premisewire/build-refusal/1", reason=reason, next=step)
                )
                text = review.call(
                    pw.verify_build_refusal, raw(report), review.data, letter, static=True
                )
                self.assertTrue(
                    text.startswith(
                        "A saved plan" if reason == "forbidden" else "Choose one letter"
                    )
                )
                review.call(
                    pw.verify_build_refusal,
                    self.packet,
                    review.data,
                    letter,
                    static=True,
                    reject=True,
                )
        for proposal in (None, "F"):
            for bad, rotation in ((b"{}", 0), (self.data, 1), (self.data, True)):
                with self.assertRaises(pw.WireError):
                    pw.explain_build_refusal(
                        bad, proposal, *self.args, **dict(self.options, rotation=rotation)
                    )
        self.assertEqual(self.host.reads, "")

    def test_static_reports_do_not_touch_sqlite_paths(self):
        authority, path = Mock(), Mock()
        args = path, path, *self.args
        opts = dict(self.review.options, authority=authority)
        for letter in ("F", "private note"):
            report = pw.explain_build_refusal_journals(self.data, letter, *args, **opts)
            pw.verify_build_refusal_journals(raw(report), self.data, letter, *args, **opts)
        authority.assert_not_called()
        self.assertFalse(path.mock_calls)

    def test_replay_on_reapproval_even_with_unchanged_facts(self):
        fresh = renew(self.review.live)
        menu = self.review.call(pw.build_action_menu, trial=fresh)
        self.assertEqual(menu["facts"], self.review.menu["facts"])
        self.assertNotEqual(raw(menu), self.data)
        for data in (self.data, raw(menu)):
            self.review.call(
                pw.verify_build_refusal, self.packet, data, "B", trial=fresh, reject=True
            )
        # The obsolete proposal fails even when the letter is still the right one.
        report = self.review.call(pw.explain_build_refusal, self.data, "A", trial=fresh)
        self.assertEqual(report["reason"], "refresh")

    def test_same_public_bytes_on_withdrawal_or_staleness_at_every_phase(self):
        refresh = b'{"format":"premisewire/build-refusal/1","next":"review","reason":"refresh"}'
        messages = set()
        for trial in self.trials.values():
            if trial["name"] == "same":
                continue
            with self.subTest(trial=trial["name"]):
                report = self.review.call(pw.explain_build_refusal, self.data, "B", trial=trial)
                self.assertEqual(raw(report), refresh)
                text = self.review.call(
                    pw.verify_build_refusal, refresh, self.data, "B", trial=trial
                )
                messages.add(text)
                self.review.call(
                    pw.verify_build_refusal, self.packet, self.data, "B", trial=trial, reject=True
                )
        self.assertEqual(
            messages,
            {
                "This review cannot support a finding. Withhold the comparison and start a fresh review."
            },
        )
        with self.assertRaises(pw.WireError):
            self.check(refresh)

    def test_bad_inputs_and_failed_authority_are_errors_without_guidance(self):
        self.options["authority"] = Mock(side_effect=OSError("private host error"))
        with self.assertRaises(pw.WireError) as exc:
            self.check(self.packet)
        self.assertNotIn("private", str(exc.exception))
        self.options["bookmark"]["answer"] = "a" * 64
        with self.assertRaises(pw.WireError):
            pw.explain_build_refusal(self.data, "B", *self.args, **self.options)
        self.options["authority"].assert_called_once()
        self.assertEqual(self.host.reads, "")

    def test_changing_saved_context_during_lookup_aborts_the_check(self):
        def alter(permission):
            self.options["expected"]["required"].pop()
            return self.host.lookup(permission)

        self.options["lookup"] = alter
        with self.assertRaises(pw.WireError):
            self.check(self.packet)
        self.assertEqual(self.host.reads, "A1")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js 22+")
    def test_two_peers_agree_on_each_kind_of_guidance(self):
        # One case per outcome plus one menu retired by a renewal.
        fresh = [
            next(s for s in self.samples if s["gold"] == k and not s["stale"])
            for k in ("keep", "replace", "first", "plan", "hold")
        ]
        stale = next(s for s in self.samples if s["stale"] and s["gold"] == "keep")
        result = crosscheck([*fresh, stale])
        self.assertEqual(result["refusals"], 37)
        self.assertEqual(result["supported"], 5)
        self.assertEqual(
            result["variants"], dict(review=1, retry=1, stop=1, keep=4, plan=4, replace=4, first=4)
        )
        self.assertEqual(result["withdrawn_rejected"], 16)
        self.assertEqual(result["policies"]["verified"]["exact"], 37)
        self.assertEqual(result["policies"]["cached"]["unsupported"], 5)
        self.assertEqual(result["policies"]["fixed"]["avoidable"], 16)
