"""A display either returns every authorized section together or withholds the result."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import premisewire as pw
from examples.correction_panel_demo import main


class PanelDemoTests(unittest.TestCase):
    def run_demo(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with (
            redirect_stdout(out),
            redirect_stderr(err),
            patch.object(pw, "prepare_correction", wraps=pw.prepare_correction) as prepare,
        ):
            code = main(args)
        opened = [call.kwargs["edit"].replacement for call in prepare.call_args_list]
        self.assertEqual(opened, ["east.pass", "west.pass"])
        return code, out.getvalue(), err.getvalue()

    def test_only_complete_sections_open_and_refresh(self):
        code, output, error = self.run_demo()
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(
            output.splitlines(),
            [
                "east.pass supported    west.pass supported",
                "Audit published a report. The desk requested a fresh panel.",
                "east.pass conflict    west.pass supported",
            ],
        )

    def test_change_during_lookup_withholds_the_whole_display(self):
        self.assertEqual(
            self.run_demo("--scenario", "changed"),
            (2, "", "Current correction panel unavailable.\n"),
        )
