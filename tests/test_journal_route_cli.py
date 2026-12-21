"""Check the offline decision against both real payloads without exposing either."""

import gzip
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples import journal_route_demo as demo
from experiments.journal_route.compare import compare, main
from premisewire import Journal, JournalStore, WireError

POLICY, OPENING, CLOSING, STUDIO, RIVAL = demo.fixture()


class OfflineComparison(unittest.TestCase):
    def test_gzip_is_separate_and_only_the_response_crosses_twice(self):
        request = OPENING.inventory(STUDIO)
        frame, suffix = CLOSING.supply(OPENING, request)
        raw = dict(
            inline=CLOSING.update(OPENING.pin), inventory=request, frame=frame, suffix=suffix
        )
        report = compare(OPENING, CLOSING, STUDIO, mbps=37, delay_us=19)
        sent = {}
        for key, message in raw.items():
            size = len(gzip.compress(message, compresslevel=6, mtime=0))
            sent[key] = min(size, len(message))
            self.assertEqual(
                report["messages"][key],
                dict(raw=len(message), sent=sent[key], gzip=size < len(message)),
            )
        for copies, name in enumerate(("first", "with_retry"), 1):
            inline = copies * sent["inline"]
            partial = sent["inventory"] + copies * (sent["frame"] + sent["suffix"])
            self.assertEqual(
                report[name]["inline"], dict(bytes=inline, projected_ns=(8000 * inline + 36) // 37)
            )
            self.assertEqual(
                report[name]["partial"],
                dict(bytes=partial, projected_ns=(8000 * partial + 36) // 37 + 19000),
            )

    def test_a_conservative_choice_can_miss_a_projected_saving(self):
        report = compare(OPENING, CLOSING, STUDIO, mbps=100, delay_us=160)
        self.assertEqual(report["route"], "inline")
        for name in ("first", "with_retry"):
            row = report[name]
            self.assertGreater(row["regret_ns"], 0)
            self.assertEqual(
                row["regret_ns"], row["inline"]["projected_ns"] - row["partial"]["projected_ns"]
            )

    def test_missing_local_and_no_missing_rows_have_distinct_costs(self):
        direct = compare(OPENING, CLOSING, None, mbps=10, delay_us=0)
        self.assertEqual(direct["route"], "inline")
        self.assertEqual(set(direct["messages"]), {"inline"})
        for name in ("first", "with_retry"):
            self.assertIsNone(direct[name]["partial"])
            self.assertEqual(direct[name]["regret_ns"], 0)
        full = compare(OPENING, CLOSING, CLOSING, mbps=10, delay_us=0)
        self.assertEqual(full["messages"]["suffix"], dict(raw=0, sent=0, gzip=False))
        self.assertEqual(full["first"]["inline"], direct["first"]["inline"])
        self.assertIsNotNone(full["first"]["partial"])

    def test_incompatible_history_stops_comparison_even_when_request_would_be_skipped(self):
        with self.assertRaises(WireError):
            compare(OPENING, CLOSING, RIVAL, mbps=10000, delay_us=10000000)
        with self.assertRaises(WireError):
            compare(OPENING, STUDIO, None, mbps=10, delay_us=0)

    def test_both_retries_must_preserve_the_saved_journal(self):
        for method in ("apply", "apply_partial"):
            original = getattr(Journal, method)

            def unexpected_write(self, *args, original=original, **kwargs):
                if self.pin == CLOSING.pin:
                    return CLOSING
                return original(self, *args, **kwargs)

            with patch.object(Journal, method, unexpected_write), self.assertRaises(WireError):
                compare(OPENING, CLOSING, STUDIO, mbps=100, delay_us=0)

    def test_gallery_uses_the_same_approval_for_both_choices(self):
        data = demo.run()
        self.assertEqual(data["approved"], "supported")
        self.assertEqual(data["conflict"], "yes")
        self.assertEqual(data["competing"], "refuted")
        self.assertEqual(data["refused"], dict(partial=True, inline=True))
        self.assertEqual(data["shared"]["route"], "partial")
        self.assertEqual(data["separate"]["route"], "inline")
        self.assertEqual(data["shared"]["messages"], data["separate"]["messages"])
        with redirect_stdout(io.StringIO()) as output:
            demo.main(["--json"])
        self.assertEqual(json.loads(output.getvalue()), data)
        with redirect_stdout(io.StringIO()) as output:
            demo.main([])
        self.assertIn("choice partial", output.getvalue())
        self.assertIn("choice inline", output.getvalue())
        with patch.object(demo, "TARGET", RIVAL.pin), self.assertRaises(RuntimeError):
            demo.run()


class ReadOnlyComparison(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.policy = self.root / "gallery.pw"
        self.policy.write_text(demo.SOURCE, encoding="utf-8")
        for journal in (CLOSING, STUDIO):
            db = JournalStore(self.root / journal.receiver, POLICY, journal.receiver)
            db.apply(journal.update(), target=journal.pin)
        self.args = [
            str(self.policy),
            "gallery",
            str(self.root / "gallery"),
            "--cache-store",
            "studio",
            str(self.root / "studio"),
            "--target",
            demo.TARGET,
            "--cache-target",
            demo.CACHE_TARGET,
            "--mbps",
            "100",
            "--delay-us",
            "0",
        ]

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir()}

    def test_no_writes_or_evidence_and_an_explicit_opening(self):
        before = self.files()
        for extra, initial in (
            ([], Journal(POLICY, "gallery")),
            (["--since", OPENING.pin], OPENING),
        ):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main([*self.args, *extra]), 0)
            report = output.getvalue()
            self.assertEqual(
                json.loads(report), compare(initial, CLOSING, STUDIO, mbps=100, delay_us=0)
            )
            for value in ("gallery", "studio", "Catalog", "rights", CLOSING.pin, STUDIO.pin):
                self.assertNotIn(value, report)
        self.assertEqual(self.files(), before)

    def test_refuse_unknown_files_stale_pins_and_invalid_link_settings(self):
        before = self.files()
        for i, value in (
            (2, str(self.root / "missing")),
            (5, str(self.root / "missing")),
            (7, RIVAL.pin),
            (9, CLOSING.pin),
            (11, "0"),
            (11, "10001"),
            (13, "-1"),
            (13, "10000001"),
            (15, STUDIO.pin),
        ):
            args = [*self.args, "--since", OPENING.pin]
            args[i] = value
            with redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(args), 1)
            self.assertEqual(output.getvalue(), "")
            self.assertNotIn(value, error.getvalue())
        self.assertEqual(self.files(), before)

    def test_required_and_unique_link_settings(self):
        for args in (
            self.args[:-2],
            self.args[:10] + self.args[12:],
            [*self.args, "--target", demo.TARGET],
            [*self.args, "--delay-us", "2"],
            [*self.args, "--mbps", "1"],
        ):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args)
