"""Check both sides of the offline Show all conversation."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from examples import correction_expansion_demo as demo
from premisewire import WireError, canonical

SHORT = """Short menu sent (175 bytes).
QA says, "Please correct my midnight map export result."
Which result did you mean?
qa:5 west.midnight West midnight map export passed.
qa:4 !east.midnight East midnight map export failed.
Show all reply sent (136 bytes).
"""
EXPANDED = (
    SHORT
    + """Both readers expanded the list locally. No full menu sent.
qa:2 east.dawn East dawn map export passed.
qa:6 labels.synced Midnight label sync finished.
qa:7 tides.loaded Morning tide data loaded.
None of these
"""
)
UNCHANGED = "No records changed.\n"
REFUSED = "Could not verify this choice. No records changed.\n"


class CorrectionExpansionDemo(unittest.TestCase):
    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_default_appends_each_row_once_and_leaves_the_choice_open(self):
        with patch.object(demo, "answer_expanded_choices") as answer:
            self.assertEqual(
                self.call(), (0, EXPANDED + "Waiting for QA to choose.\n" + UNCHANGED, "")
            )
            answer.assert_not_called()

    def test_local_displays_and_private_channel(self):
        desk, qa = demo.Reader(), demo.Reader()
        self.assertIsNot(desk.current, qa.current)
        before = [(r.current.pin, r.current.update()) for r in (desk, qa)]
        with (
            patch.object(demo, "Reader", side_effect=[desk, qa]),
            patch.object(demo, "send", wraps=demo.send) as send,
        ):
            self.assertEqual(self.call("--select", "qa:2")[0], 0)
        self.assertEqual([(r.current.pin, r.current.update()) for r in (desk, qa)], before)
        self.assertEqual(desk.display, qa.display)
        self.assertIsNot(desk.display, qa.display)
        self.assertEqual(
            json.loads(qa.display)["choices"], ["qa:5", "qa:4", "qa:2", "qa:6", "qa:7"]
        )
        packets = [call.args[1] for call in send.call_args_list]
        self.assertEqual(packets[:2], [desk.menu, qa.more])
        self.assertEqual(
            [json.loads(packet)["format"] for packet in packets],
            [
                "premisewire/correction-choices/1",
                "premisewire/correction-choice/1",
                "premisewire/expanded-choice/1",
            ],
        )
        for packet in [*packets, desk.display]:
            self.assertEqual(packet, canonical(json.loads(packet)).encode())

    def test_original_and_appended_ids_and_explicit_none(self):
        for key in ("qa:5", "qa:4", "qa:2", "qa:6", "qa:7"):
            with self.subTest(key=key):
                result = f"Final packet sent (138 bytes).\nQA selected {key} for review.\n"
                self.assertEqual(self.call("--select", key), (0, EXPANDED + result + UNCHANGED, ""))
        question = 'Final packet sent (136 bytes).\nReviewer asks, "Which run should we look at?"\n'
        self.assertEqual(self.call("--none"), (0, EXPANDED + question + UNCHANGED, ""))

    def test_unavailable_ids_second_expansion_and_free_text_are_withheld(self):
        for key in ("qa:1", "qa:3", "ops:1", "all", "private note", ""):
            with self.subTest(key=key):
                self.assertEqual(self.call("--select", key), (2, EXPANDED, REFUSED))

    def test_changed_context_and_replayed_show_all_block_even_none(self):
        for scenario, message in (
            ("withdrawn", "QA withdrew the West report before verification."),
            ("renewed", "The host renewed display permission before verification."),
            ("replay", "The earlier Show all reply replaced the final answer."),
        ):
            for flags in (("--select", "qa:4"), ("--none",)):
                with self.subTest(scenario=scenario, flags=flags):
                    size = 136 if scenario == "replay" or "--none" in flags else 138
                    sent = f"{message}\nFinal packet sent ({size} bytes).\n"
                    self.assertEqual(
                        self.call(*flags, "--scenario", scenario), (2, EXPANDED + sent, REFUSED)
                    )

    def test_failed_expansion_never_displays_extra_labels_or_private_errors(self):
        with patch.object(demo, "expand_correction_choices", side_effect=WireError("private")):
            self.assertEqual(self.call("--none"), (2, SHORT, REFUSED))
