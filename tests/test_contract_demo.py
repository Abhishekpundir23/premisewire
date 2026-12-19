"""Display only complete synthetic contract reports, with optional recorded OPA timing."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import contract_demo as demo


def embedded(page):
    tag = '<script id="study" type="application/json">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class ContractDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = demo.study()
        cls.measured = deepcopy(cls.fixture)
        cls.measured["engine"] = "opa"
        for i, metrics in enumerate(cls.measured["methods"].values(), 1):
            metrics["median_ns"] = 10_001 * i

    def test_default_report_uses_the_untimed_simulation(self):
        with patch.object(demo, "study", return_value=self.fixture) as simulate:
            page = demo.render()
            simulate.assert_called_once_with()
        self.assertEqual(page, demo.render(self.fixture))
        report = embedded(page)
        self.assertEqual(report, self.fixture)
        self.assertEqual(report["engine"], "fixture")
        for metrics in report["methods"].values():
            self.assertIsNone(metrics["median_ns"])
        self.assertIn("Simulated Rego", page)
        self.assertIn("Open Policy Agent did not run", page)

    def test_display_answers_only_for_matching_deliveries(self):
        rows = embedded(demo.render(self.fixture))["rows"]
        self.assertEqual(len(rows), 192)
        self.assertEqual(sum(len(row["answers"]) for row in rows), 576)
        for row in rows:
            aligned = row["scenario"] == "aligned"
            self.assertEqual(len(row["answers"]), 4 if aligned else 0)
            self.assertEqual(row["outcomes"]["contract"] == "checked", aligned)
            if row["scenario"] == "split":
                self.assertEqual(
                    row["outcomes"], dict(app="checked", queue="checked", contract="reject")
                )

    def test_pinned_scripts_and_no_network(self):
        page = demo.render(self.measured)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            content = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            pin = b64encode(sha256(content.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{pin}'", page)

    def test_invalid_reports_cannot_carry_extra_fields_or_withheld_answers(self):
        for change in (
            lambda r: r["rows"].pop(),
            lambda r: r["rows"][0].update(reviewer="private"),
            lambda r: r["rows"][0].update(version="</script><script>"),
            lambda r: r["rows"][-1].update(answers=["supported"] * 4),
            lambda r: r["methods"]["app"].update(median_ns=True),
            lambda r: r["methods"]["contract"].update(stale=False),
            lambda r: r.update(engine="fixture"),
        ):
            report = deepcopy(self.measured)
            change(report)
            with self.assertRaises(ValueError):
                demo.render(report)

    def test_cli_preserves_recorded_costs_without_rerunning_experiment(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "measured.json"
            path.write_text(json.dumps(self.measured))
            with (
                patch("sys.argv", ["demo", str(path)]),
                patch.object(demo, "study") as study,
                redirect_stdout(StringIO()) as out,
            ):
                demo.main()
            study.assert_not_called()
            page = out.getvalue()
            self.assertEqual(embedded(page), self.measured)
            self.assertIn("Recorded OPA run", page)

    def test_cli_rejects_bad_input_without_echo_or_fallback(self):
        with TemporaryDirectory() as tmp, patch.object(demo, "study") as study:
            path = Path(tmp) / "input.json"
            for raw in (
                "null",
                "[]",
                '{"private":1}',
                '{"engine":"private",' + json.dumps(self.measured)[1:],
            ):
                path.write_text(raw)
                with (
                    patch("sys.argv", ["demo", str(path)]),
                    redirect_stdout(StringIO()) as out,
                    redirect_stderr(StringIO()) as err,
                    self.assertRaises(SystemExit) as error,
                ):
                    demo.main()
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("private", err.getvalue())
            study.assert_not_called()
