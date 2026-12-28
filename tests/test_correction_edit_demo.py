"""Check the approval demo against the stored review entry and journal boundaries."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import premisewire as pw
from examples import correction_edit_demo as demo
from examples.correction_choices_demo import THREAD, journal

PREVIEW = """QA selected qa:4 for review. East was marked failed.
Proposed east.midnight    refuted -> supported
Evidence    The final East export passed validation.
"""
CONFIRMED = """Confirmation lost. Reopening the replica and review queue.
Retry    duplicate
Verified east.midnight    supported
"""


class CorrectionEditDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        folder = Path(self.enterContext(TemporaryDirectory()))
        with (
            patch.object(demo, "TemporaryDirectory") as temporary,
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()) as err,
        ):
            temporary.return_value.__enter__.return_value = folder
            code = demo.main(args)
        queue = pw.CorrectionQueue(folder / "review.sqlite")
        self.assertEqual(
            queue.entries(),
            [dict(conversation="map-a", sequence=1, stage="expanded", selection="qa:4")],
        )
        replica = pw.Replica(folder / "replica.sqlite", pw.parse(THREAD)[0])
        return code, out.getvalue(), err.getvalue(), replica.journal("desk")

    def test_selection_and_preview_leave_the_original_journal_intact(self):
        with patch.object(pw, "confirm_correction") as confirm:
            code, out, err, saved = self.run_demo()
        confirm.assert_not_called()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            out, PREVIEW + "Preview only. Run with --approve to confirm this example.\n"
        )
        self.assertEqual(saved.pin, journal().pin)

    def test_explicit_approval_and_retry_publish_one_atomic_correction(self):
        with patch.object(pw, "confirm_correction", wraps=pw.confirm_correction) as confirm:
            code, out, err, saved = self.run_demo("--approve")
        self.assertEqual((code, out, err), (0, PREVIEW + CONFIRMED, ""))
        first, retry = confirm.call_args_list
        self.assertIsNot(first.args[0], retry.args[0])
        self.assertIsNot(first.args[1], retry.args[1])
        self.assertEqual(first.args[2:], retry.args[2:])
        self.assertIs(first.kwargs["approved"], True)
        self.assertIs(retry.kwargs["approved"], True)
        self.assertEqual(saved.pins[:-1], journal().pins)
        self.assertEqual(saved.boundaries[-1], dict(kind="commit", events=["qa:8", "qa:9"]))
        self.assertEqual(
            [(e.kind, e.value) for e in saved.events[-2:]],
            [("retract", "qa:4"), ("assert", "east.midnight")],
        )
        self.assertEqual(saved.visibility("east.midnight")["after"], "supported")

    def test_refused_confirmations_preserve_the_current_evidence(self):
        for scenario, message in (
            ("revoked", "QA lost write permission before confirmation."),
            ("changed", "QA withdrew qa:4 before confirmation."),
        ):
            with self.subTest(scenario=scenario):
                code, out, err, saved = self.run_demo("--approve", "--scenario", scenario)
                self.assertEqual((code, out), (2, PREVIEW + message + "\n"))
                self.assertEqual(err, "Check the review and journal before continuing.\n")
                if scenario == "revoked":
                    self.assertEqual(saved.pin, journal().pin)
                else:
                    self.assertEqual(saved.pins[:-1], journal().pins)
                    self.assertEqual(saved.visibility("east.midnight")["after"], "unknown")

    def test_lost_receipt_does_not_report_success_when_independent_replay_fails(self):
        with patch.object(pw, "verify_correction_change", side_effect=pw.WireError("private")):
            code, out, err, saved = self.run_demo("--approve")
        self.assertEqual(code, 2)
        self.assertEqual(
            out, PREVIEW + "Confirmation lost. Reopening the replica and review queue.\n"
        )
        self.assertEqual(err, "Check the review and journal before continuing.\n")
        self.assertEqual(saved.pins[:-1], journal().pins)
