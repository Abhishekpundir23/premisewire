"""Check the offline decision table viewer and its bounded cost import."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import table_demo as demo


def embedded(page):
    tag = '<script type="application/json" id="demo">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class TableDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = demo.study()
        cls.report = dict(
            engine="opa",
            histories=72,
            repeats=3,
            setup_repeats=3,
            rows=[
                dict(
                    version=version,
                    source_bytes=source,
                    wire_bytes=wire,
                    table_bytes=429,
                    compile_ns=1000,
                    prepare_ns=50,
                    median_ns=dict(direct=5, wire=100, opa=200, cold=100, prepared=50),
                    break_even=dict(cold=10, prepared=7),
                )
                for version, source, wire in (("v1", 596, 477), ("v2", 637, 550))
            ],
        )

    def setUp(self):
        self.study = self.enterContext(patch.object(demo, "study", return_value=self.fixture))

    def test_default_uses_only_offline_rows(self):
        page = demo.render()
        self.study.assert_called_once_with()
        self.assertEqual(page, demo.render())
        self.assertEqual(embedded(page), dict(study=self.fixture, cost=None))
        self.assertEqual(self.fixture["engine"], "fixture")
        self.assertIn('<section id="budget" hidden', page)

    def test_reconstruct_both_approved_tables_from_embedded_answers(self):
        data = embedded(demo.render())["study"]
        rows = data["rows"]
        keys = ["".join(t) for t in product("YNU", repeat=3)]
        self.assertEqual([row["key"] for row in rows], keys)
        for version in ("v1", "v2"):
            pins = data["versions"][version]
            lines = [
                "pwtable 1",
                "rego " + pins["rego"],
                "facts current continuous citation",
                "goals " + " ".join(data["goals"]),
            ]
            for row in rows:
                codes = "".join(status[0].upper() for status in row[version])
                lines.append(row["key"] + " " + codes)
            raw = ("\n".join(lines) + "\n").encode("ascii")
            self.assertEqual(len(raw), pins["bytes"])
            self.assertEqual(sha256(raw).hexdigest(), pins["artifact"])
        self.assertEqual(sum(r["v1"] != r["v2"] for r in rows), 9)
        self.assertEqual((data["changed"], data["unchanged"], data["rejected"]), (33, 39, 72))

    def test_pinned_scripts_and_no_network(self):
        for page in (demo.render(), demo.render(self.report)):
            self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
            self.assertIn("default-src 'none'", page)
            for tag in ("script", "style"):
                content = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
                pin = b64encode(sha256(content.encode()).digest()).decode()
                self.assertIn(f"{tag}-src 'sha256-{pin}'", page)

    def test_report_can_include_a_slower_table_without_a_crossover(self):
        report = deepcopy(self.report)
        row = report["rows"][0]
        row["median_ns"]["opa"] = 50
        row["break_even"] = dict(cold=None, prepared=None)
        self.assertEqual(embedded(demo.render(report)), dict(study=self.fixture, cost=report))

    def test_reject_unexpected_data_and_inconsistent_costs_before_study(self):
        for change in (
            lambda r: r.update(study=self.fixture),
            lambda r: r["rows"].pop(),
            lambda r: r["rows"][1].update(version="</script>"),
            lambda r: r["rows"][1].update(table_bytes=430),
            lambda r: r["rows"][0]["median_ns"].update(opa=True),
            lambda r: r["rows"][0]["break_even"].update(prepared=6),
        ):
            report = deepcopy(self.report)
            change(report)
            with self.assertRaises(ValueError):
                demo.render(report)
        self.study.assert_not_called()

    def test_cli_imports_costs_separately_from_the_generated_rows(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps(self.report))
            with patch("sys.argv", ["demo", str(path)]), redirect_stdout(StringIO()) as out:
                demo.main()
            self.study.assert_called_once_with()
            self.assertEqual(embedded(out.getvalue()), dict(study=self.fixture, cost=self.report))

    def test_cli_rejects_bad_input_without_echo_or_fallback(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            for raw in (
                "null",
                "[]",
                '{"private":1}',
                '{"engine":"private",' + json.dumps(self.report)[1:],
                json.dumps(self.report) + " " * demo.MAX_PACKET,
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
            self.study.assert_not_called()
