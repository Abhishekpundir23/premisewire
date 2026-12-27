"""Replay the map export over PWS1 and verify what reaches the unchanged queue."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import premisewire as pw
from examples import correction_frame_demo as demo

REFUSED = "Could not verify this delivery. The journal is read-only.\n"


class CorrectionFrameDemo(unittest.TestCase):
    def run_demo(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_compact_round_trip_and_retry_after_reopen(self):
        with (
            patch.object(demo, "deliver", wraps=demo.deliver) as delivered,
            patch.object(demo, "receive", wraps=demo.receive) as received,
        ):
            code, out, err = self.run_demo()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Retry returned duplicate for entry 1.", out)
        self.assertIn("Review entries after retry    1", out)
        self.assertIn("PWS1    175 + 46 + 50 + 50 = 321", out)
        self.assertIn("Routed JSON    175 + 234 + 239 + 239 = 887", out)
        self.assertIn("JSON with route supplied separately    175 + 136 + 138 + 138 = 587", out)
        calls = [c.args for c in received.call_args_list]
        frames = [c.args[2] for c in delivered.call_args_list]
        self.assertEqual(
            [c[3:] for c in calls],
            [
                ("atlas-a", "short", "all"),
                ("atlas-a", "expanded", "qa:4"),
                ("atlas-a", "expanded", "qa:4"),
            ],
        )
        self.assertIsNot(calls[1][0], calls[2][0])
        self.assertEqual(frames[1], frames[2])
        self.assertEqual([len(frame) for frame in frames], [46, 50, 50])
        for raw, call in zip(frames, calls, strict=True):
            self.assertEqual(raw[:4], b"PWS1")
            self.assertEqual(
                raw, pw.pack_correction_submission(call[2], conversation=call[3], stage=call[4])
            )

    def test_clarification_has_its_own_selector_and_no_journal_edit(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()) as out:
            path = Path(directory) / "qa.sqlite"
            desk, qa = demo.Reader(), demo.Reader()
            before = desk.current.update()
            with (
                patch.object(demo, "Reader", side_effect=[desk, qa]),
                patch.object(demo, "deliver", wraps=demo.deliver) as sent,
            ):
                demo.review(path, "retry", None)
            self.assertEqual([c.args[2][-1] for c in sent.call_args_list], [255, 0, 0])
            self.assertIn("PWS1    175 + 46 + 46 + 46 = 313", out.getvalue())
            self.assertEqual(
                pw.CorrectionQueue(path).entries(),
                [dict(sequence=1, conversation="atlas-a", stage="expanded", selection=None)],
            )
            self.assertEqual(desk.current.update(), before)
            self.assertEqual(qa.current.update(), before)

    def test_wrong_route_and_stale_messages_do_not_add_a_decision(self):
        for scenario, count in [("crossed", 0), ("withdrawn", 0), ("renewed", 1)]:
            for flags in ((), ("--none",)):
                with self.subTest(scenario=scenario, flags=flags), TemporaryDirectory() as tmp:
                    with patch.object(demo, "TemporaryDirectory") as folder:
                        folder.return_value.__enter__.return_value = tmp
                        code, out, err = self.run_demo("--scenario", scenario, *flags)
                    self.assertEqual((code, err), (2, REFUSED))
                    self.assertNotIn("Retry returned", out)
                    queue = pw.CorrectionQueue(Path(tmp) / "review.sqlite")
                    self.assertEqual(len(queue.entries()), count)
                    expected = "recorded" if count else "expanded"
                    self.assertEqual(queue.status("atlas-a")["stage"], expected)

    def test_changed_digest_can_decode_but_cannot_pass_verification(self):
        with TemporaryDirectory() as tmp:
            desk = demo.Reader()
            queue = pw.CorrectionQueue.create(Path(tmp) / "queue.sqlite")
            _, more, final = demo.prepare(queue, desk, "qa:4")
            demo.deliver(queue, desk, demo.options(more, "short")[0], "short", "all")
            frame = bytearray(demo.options(final, "expanded")[0])
            frame[6 + len(demo.NAME)] ^= 1
            data = bytes(frame)
            pw.unpack_correction_submission(data, conversation=demo.NAME, stage="expanded")
            self.assertRaises(pw.WireError, demo.deliver, queue, desk, data, "expanded", "qa:4")
            self.assertEqual(queue.entries(), [])

    def test_decode_failure_never_falls_back_to_json(self):
        with (
            patch.object(pw, "unpack_correction_submission", side_effect=pw.WireError("private")),
            patch.object(demo, "receive") as submit,
        ):
            code, _, err = self.run_demo()
            self.assertEqual((code, err), (2, REFUSED))
            submit.assert_not_called()
