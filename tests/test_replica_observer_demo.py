"""Check public output and the live grants behind the offline walkthrough."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import premisewire as pw
from examples import replica_observer_demo as demo

READS = """East export after correction    supported    2 access checks    0 fetches
Same publication    supported    2 access checks    0 fetches
After a missed Audit report    conflict    3 access checks    1 fetch
Reopened reader    conflict    2 access checks    0 fetches
"""
RENEWED = """Earlier answer rejected after access renewal    2 access checks
Same publication, new grant    conflict    2 access checks    0 fetches
"""
UNAVAILABLE = "Current correction answer unavailable.\n"


class ReplicaObserverDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_recovery_survives_restart_but_old_answer_expires_on_renewal(self):
        answers = []
        refresh = pw.refresh_correction_answer

        def record(*args, **kwargs):
            answer = refresh(*args, **kwargs)
            answers.append(answer)
            return answer

        with (
            patch.object(pw, "refresh_correction_answer", side_effect=record),
            patch.object(
                pw, "verify_correction_answer", wraps=pw.verify_correction_answer
            ) as verify,
        ):
            self.assertEqual(self.run_demo(), (0, READS + RENEWED, ""))
        first, warm, recovered, reopened, renewed = answers
        self.assertEqual(first, warm)
        self.assertNotEqual(recovered["pin"], first["pin"])
        self.assertEqual(recovered, reopened)
        self.assertEqual((reopened["support"], reopened["opposition"]), (1, 1))
        verify.assert_called_once()
        self.assertEqual(verify.call_args.args[0], pw.canonical(reopened).encode())
        self.assertEqual(renewed, dict(reopened, generation=reopened["generation"] + 1))

    def test_revocation_withholds_the_final_display(self):
        self.assertEqual(self.run_demo("--scenario", "revoked"), (2, READS, UNAVAILABLE))

    def test_refusal_hides_the_goal_and_underlying_error(self):
        with patch.object(pw, "refresh_correction_answer", side_effect=pw.WireError("private")):
            self.assertEqual(self.run_demo(), (2, "", UNAVAILABLE))

    def test_unexpected_acceptance_of_a_stale_grant_stops_the_demo(self):
        with patch.object(pw, "verify_correction_answer", return_value={}):
            self.assertEqual(self.run_demo(), (2, READS, UNAVAILABLE))
