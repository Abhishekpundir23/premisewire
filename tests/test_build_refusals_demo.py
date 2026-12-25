"""Only verified text leaves the local SQLite example."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import build_refusals_demo as demo
from premisewire import WireError

REFRESH = "This review cannot support a finding. Withhold the comparison and start a fresh review."
NO_REPORT = "No verified refusal to display.\n"


class RefusalDemo(unittest.TestCase):
    def call(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = demo.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_only_verified_text_is_printed(self):
        text = (
            "The saved second answer has changed. Use the replacement, including any uncertainty."
        )
        self.assertEqual(self.call(), (0, text + "\n", ""))
        self.assertEqual(self.call("--proposal", "B"), (2, "", NO_REPORT))
        self.assertEqual(
            self.call("--proposal", "private input"),
            (0, "Choose one letter from A through F. Submit it with the displayed menu.\n", ""),
        )

    def test_renewal_and_withdrawal_share_one_public_message(self):
        for scenario, stale in (
            ("renewed", True),
            ("withdrawn-first", False),
            ("withdrawn-second", False),
        ):
            with self.subTest(scenario=scenario):
                args = ["--scenario", scenario]
                if stale:
                    args.append("--stale")
                self.assertEqual(self.call(*args), (0, REFRESH + "\n", ""))

    def test_rotation_and_verification_failure(self):
        self.assertEqual(
            self.call("--rotation", "5"),
            (
                0,
                "A saved plan cannot authorize an archive read. Stop and request separate permission.\n",
                "",
            ),
        )
        with patch.object(demo, "verify_build_refusal_journals", side_effect=WireError("private")):
            self.assertEqual(self.call(), (2, "", NO_REPORT))

    def test_approval_renewed_between_issue_and_display(self):
        root = Path(self.enterContext(TemporaryDirectory())) / "review"
        demo.create(root, "renewed")
        approval = root / "authority.json"
        latest = approval.read_bytes()
        approval.write_bytes((root / "saved-authority.json").read_bytes())
        explain = demo.explain_build_refusal_journals

        def renew(*args, **kwargs):
            report = explain(*args, **kwargs)
            approval.write_bytes(latest)
            return report

        with patch.object(demo, "explain_build_refusal_journals", renew):
            with self.assertRaises(WireError):
                demo.review(root, proposal="B")
