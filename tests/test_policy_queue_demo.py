"""Check the offline replay against the two readers and the local measurement matrix."""

import json
import shutil
import unittest
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import policy_queue_demo as demo


def data(page):
    tag = '<script id="study" type="application/json">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


def measurements():
    return dict(
        repeats=3,
        samples=12,
        rows=[
            dict(
                n=n,
                policies=p,
                direct=dict(ns=1, peak_bytes=2),
                full=dict(ns=2, peak_bytes=3),
                queue=dict(ns=3, peak_bytes=4),
            )
            for n, p in demo.SHAPES
        ],
    )


@unittest.skipUnless(shutil.which("node"), "Node.js required for the two-service replay")
class PolicyQueueDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = demo.study()

    def replay(self, report):
        with patch.object(demo, "study", return_value=report):
            return demo.render()

    def test_all_trials_and_only_checked_answers(self):
        page = self.replay(self.report)
        self.assertEqual(self.replay(self.report), page)
        replay = data(page)
        self.assertIsNone(replay["cost"])
        self.assertEqual(replay["shapes"], [dict(n=n, policies=p) for n, p in demo.SHAPES])
        for field in ("counts", "histories"):
            self.assertEqual(replay[field], self.report[field])
        for row, actual in zip(replay["rows"], self.report["rows"], strict=True):
            shown = {k: actual[k] for k in ("scenario", "size", "policies", "outcome", "reads")}
            if actual["outcome"] == "checked":
                answers = actual["decision"]["answers"]
                pins = list(dict.fromkeys(answer["policy"] for answer in answers))
                shown["answers"] = [
                    dict(policy=pins.index(a["policy"]) + 1, goal=a["goal"], status=a["status"])
                    for a in answers
                ]
            self.assertEqual(row, shown)

    def test_private_fields_never_embedded_even_if_a_denied_trial_has_records(self):
        report = deepcopy(self.report)
        for row in report["rows"]:
            row["key"] = "private-history-" + row["key"]
            row["reads"]["extra"] = "private-metadata"
            if row["outcome"] == "checked":
                row["decision"]["reviewer"] = "private-reviewer"
                row["decision"]["answers"][0]["fired"] = ["private-rule"]
            else:
                row["decision"] = {"answers": [{"goal": "private-answer"}]}
        self.assertEqual(self.replay(report), self.replay(self.report))

    def test_inconsistent_counts_or_partial_results_fail(self):
        for change in (
            lambda r: r.update(histories=0),
            lambda r: r["counts"].update(deny=False),
            lambda r: r["rows"][0].update(bytes=31),
            lambda r: r["rows"][0]["reads"].update(feed=True),
            lambda r: r["rows"][0]["reads"].update(authority=2),
            lambda r: r["rows"][0]["decision"]["answers"].pop(),
            lambda r: r["rows"][0].update(scenario="final"),
        ):
            report = deepcopy(self.report)
            change(report)
            with self.assertRaises(ValueError):
                self.replay(report)

    def test_checked_goal_is_inert_and_page_is_pinned(self):
        report = deepcopy(self.report)
        marker = "</script><script>__STYLE_HASH__ __STUDY__</script>"
        report["rows"][0]["decision"]["answers"][0]["goal"] = marker
        page = self.replay(report)
        self.assertNotIn(marker, page)
        self.assertEqual(data(page)["rows"][0]["answers"][0]["goal"], marker)
        self.assertNotRegex(page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            source = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            pin = b64encode(sha256(source.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{pin}'", page)

    def test_optional_report_cli_preserves_exact_measurements(self):
        cost = measurements()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "cost.json"
            path.write_text(json.dumps(cost))
            with (
                patch("sys.argv", ["demo", str(path)]),
                patch.object(demo, "study", return_value=self.report),
                redirect_stdout(StringIO()) as output,
            ):
                demo.main()
            self.assertEqual(data(output.getvalue())["cost"], cost)


class InvalidMeasurements(unittest.TestCase):
    def test_validate_before_running_the_study(self):
        with patch.object(demo, "study") as study:
            for change in (
                lambda c: c["rows"].pop(),
                lambda c: c["rows"][0]["queue"].update(ns=True),
                lambda c: c["rows"][0]["direct"].update(peak_bytes=2**53),
                lambda c: c["rows"][0]["full"].update(private="hidden"),
            ):
                cost = measurements()
                change(cost)
                with self.assertRaises(ValueError):
                    demo.render(cost)
            study.assert_not_called()

    def test_reject_null_or_duplicate_keys_without_emitting_a_page(self):
        with TemporaryDirectory() as tmp, patch.object(demo, "study") as study:
            path = Path(tmp) / "cost.json"
            valid = json.dumps(measurements())
            for raw in ("null", '{"samples": 12, ' + valid[1:]):
                path.write_text(raw)
                with (
                    patch("sys.argv", ["demo", str(path)]),
                    redirect_stdout(StringIO()) as output,
                    redirect_stderr(StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    demo.main()
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
            study.assert_not_called()
