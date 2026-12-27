"""Exercise the Atlas retry demo against a real temporary queue."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import correction_queue_demo as demo
from premisewire import CorrectionQueue, WireError, canonical

START = """QA opened the same midnight map export question twice.
QA expanded both lists. The queue contains 0 entries.
"""
LOST = "The first acknowledgement was lost. Reopening the queue.\n"
RETRY = """atlas-a returned duplicate for entry 1.
atlas-b returned recorded for entry 2.
2 entries for review. The journal is read-only.
"""
REFUSED = "Could not verify this delivery. The journal is read-only.\n"


class CorrectionQueueDemo(unittest.TestCase):
    def run_demo(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_one_lost_acknowledgement_and_two_distinct_answers(self):
        with patch.object(demo, "receive", wraps=demo.receive) as receive:
            self.assertEqual(
                self.run_demo(), (0, START + "QA chose East (qa:4) twice.\n" + LOST + RETRY, "")
            )
        calls = [c.args for c in receive.call_args_list]
        self.assertEqual(
            [c[3:] for c in calls],
            [
                ("atlas-a", "short", "all"),
                ("atlas-b", "short", "all"),
                ("atlas-a", "expanded", "qa:4"),
                ("atlas-a", "expanded", "qa:4"),
                ("atlas-b", "expanded", "qa:4"),
            ],
        )
        self.assertIsNot(calls[2][0], calls[3][0])
        self.assertEqual(calls[2][2], calls[3][2])
        self.assertNotEqual(calls[2][2], calls[4][2])
        self.assertEqual(json.loads(calls[2][2])["reply"], json.loads(calls[4][2])["reply"])
        for _, _, data, name, stage, _ in calls:
            packet = json.loads(data)
            self.assertEqual(canonical(packet).encode(), data)
            self.assertEqual((packet["conversation"], packet["stage"]), (name, stage))

    def test_none_also_records_once_per_conversation_and_leaves_journal_untouched(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as out:
            path = Path(tmp) / "entries.sqlite"
            desk = demo.Reader()
            before = desk.current.update()
            with patch.object(demo, "Reader", side_effect=[desk, demo.Reader(), demo.Reader()]):
                demo.review(path, "retry", None)
            self.assertEqual(
                out.getvalue(), START + "QA chose None of these twice.\n" + LOST + RETRY
            )
            self.assertEqual(desk.current.update(), before)
            self.assertEqual(
                CorrectionQueue(path).entries(),
                [
                    dict(sequence=i, conversation=name, stage="expanded", selection=None)
                    for i, name in enumerate(("atlas-a", "atlas-b"), 1)
                ],
            )

    def test_misdelivery_and_stale_actions_leave_no_extra_entry(self):
        for scenario, message, count in (
            ("crossed", "The atlas-a packet arrived in atlas-b.", 0),
            ("withdrawn", "QA withdrew West before the first answer arrived.", 0),
            ("renewed", "Display permission changed before the retry.", 1),
        ):
            for flags in ((), ("--none",)):
                with self.subTest(scenario=scenario, flags=flags), TemporaryDirectory() as tmp:
                    with patch.object(demo, "TemporaryDirectory") as folder:
                        folder.return_value.__enter__.return_value = tmp
                        code, out, err = self.run_demo("--scenario", scenario, *flags)
                    self.assertEqual((code, err), (2, REFUSED))
                    self.assertIn(message, out)
                    self.assertNotIn("returned", out)
                    queue = CorrectionQueue(Path(tmp) / "review.sqlite")
                    self.assertEqual(
                        [r["conversation"] for r in queue.entries()], ["atlas-a"] * count
                    )
                    self.assertEqual(queue.status("atlas-b")["stage"], "expanded")

    def test_no_private_error_or_success_on_failed_registration(self):
        with patch.object(demo.CorrectionQueue, "register", side_effect=WireError("private")):
            self.assertEqual(self.run_demo(), (2, "", REFUSED))
