"""Exercise the offline second reader and inspect its independent display grants."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import premisewire as pw
from examples import correction_answer_demo as demo

OPENING = """QA corrected the East export from failed to passed.
Current east.pass    supported
Active reports    1 for, 0 against
The reader missed an update.
Current correction answer unavailable.
Restarting and fetching the missing report.
"""
RECOVERED = """The reader rejected a late copy of the earlier correction.
Current east.pass    conflict
Active reports    1 for, 1 against
At correction    supported
"""
UNAVAILABLE = "Current correction answer unavailable.\n"


class CorrectionAnswerDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        readings = []
        render = pw.render_correction_answer

        def observe(data, before, after, current, edit, **context):
            readings.append((before, after, current, context["latest"]()))
            return render(data, before, after, current, edit, **context)

        with (
            patch.object(pw, "render_correction_answer", side_effect=observe),
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()) as err,
        ):
            code = demo.main(args)
        return (code, out.getvalue(), err.getvalue()), readings

    def test_missing_update_blocks_the_old_answer_until_independent_replay(self):
        result, readings = self.run_demo()
        self.assertEqual(result, (0, OPENING + RECOVERED, ""))
        (before, after, original, grant), (_, _, stale, live), (start, saved, fresh, now) = readings
        self.assertEqual(original.pin, grant["pin"])
        self.assertEqual(stale.pin, after.pin)
        self.assertNotEqual(stale.pin, live["pin"])
        self.assertIsNot(before, start)
        self.assertIsNot(after, saved)
        self.assertEqual((before.pin, after.pin), (start.pin, saved.pin))
        self.assertEqual(fresh.pin, live["pin"])
        self.assertEqual(live, now)
        self.assertEqual(
            fresh.boundaries,
            [
                dict(kind="commit", events=["qa:1"]),
                dict(kind="commit", events=["qa:2", "qa:3"]),
                dict(kind="commit", events=["audit:1"]),
            ],
        )
        self.assertEqual(fresh.visibility("east.pass", since=after.pin)["after"], "conflict")

    def test_revocation_withholds_the_result_even_after_catching_up(self):
        result, readings = self.run_demo("--scenario", "revoked")
        self.assertEqual(result, (2, OPENING + "The reader lost access.\n", UNAVAILABLE))
        _, _, recovered, grant = readings[-1]
        self.assertEqual(recovered.pin, readings[1][3]["pin"])
        self.assertIsNone(grant)

    def test_refusal_never_prints_private_failure_details_or_a_cached_answer(self):
        with patch.object(pw, "render_correction_answer", side_effect=pw.WireError("private")):
            result, readings = self.run_demo()
        self.assertEqual(len(readings), 1)
        self.assertEqual(result, (2, "", UNAVAILABLE))
