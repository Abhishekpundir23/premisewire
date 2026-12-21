"""The publisher's stdout is the reviewer's stdin. Reads require the expected tip."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from premisewire import JournalStore, parse
from premisewire.cli import main

D = Path(__file__).resolve().parents[1] / "examples" / "journal"
A, B = str(D / "before.pw"), str(D / "after.pw")
FIRST, LAST = str(D / "before.json"), str(D / "after.json")


class JournalCLITest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = str(Path(temp.name) / "journal.db")
        self.start = self.call("pin", "release", A, FIRST).decode().strip()
        self.tip = self.call("pin", "release", B, LAST).decode().strip()
        self.show = ("show", "release", A, self.db, "release.ready")
        self.accept = ("apply", "release", A, self.db, "-")
        self.send = ("send", "release", B, LAST, "--since", self.start)

    def call(self, *args, data=b"", fail=False):
        err = StringIO()
        with TextIOWrapper(BytesIO(), encoding="utf-8") as out, TextIOWrapper(BytesIO(data)) as inp:
            with redirect_stderr(err), redirect_stdout(out), patch("sys.stdin", inp):
                try:
                    status = main(["journal", *args])
                except SystemExit as exc:
                    status = exc.code
            out.flush()
            result = out.buffer.getvalue()
        self.assertEqual(status, 2 if fail else 0, err.getvalue())
        if fail:
            self.assertEqual(result, b"")
            self.assertTrue(err.getvalue().strip())
        else:
            self.assertEqual(err.getvalue(), "")
        return result

    def seed(self):
        msg = self.call("send", "release", A, FIRST)
        result = json.loads(self.call(*self.accept, "--target", self.start, data=msg))
        self.assertEqual(result["pin"], self.start)
        self.assertEqual(result["events"], 2)

    def test_full_then_suffix_and_checked_report(self):
        self.seed()
        msg = self.call(*self.send)
        self.assertEqual(len(msg), 127)
        ack = self.call(*self.accept, "--target", self.tip, data=msg)
        self.assertEqual(ack, self.call(*self.accept, "--target", self.tip, data=msg))
        report = json.loads(self.call(*self.show, "--target", self.tip, "--since", self.start))
        self.assertEqual(report["events"], 2)
        self.assertEqual(report["findings"]["returned"], "yes")
        self.call(*self.show, "--target", self.start, fail=True)
        self.call(*self.show, "--target", self.tip, "--since", report["before_snapshot"], fail=True)

    def test_cached_replay_requires_correct_source_and_cache(self):
        self.seed()
        msg = self.call(*self.send, "--cached")
        self.assertEqual(len(msg), 38)
        for option in [(), ("--cache", A), ("--cache", str(D.parent / "visibility" / "after.pw"))]:
            self.call(*self.accept, "--target", self.tip, *option, data=msg, fail=True)
        self.call(*self.show, "--target", self.start)
        self.call(*self.accept, "--target", self.tip, "--cache", B, data=msg)
        policy, _ = parse(Path(A).read_text())
        self.assertEqual(JournalStore(self.db, policy, "release").read().pin, self.tip)

    def test_cache_store_reads_the_events_but_never_adopts_the_other_saves(self):
        other = str(Path(self.db).with_name("cache #2.db"))
        groups = str(D / "together.json")
        pin = self.call("pin", "archive", B, groups).decode().strip()
        self.call(
            "apply",
            "archive",
            A,
            other,
            "-",
            "--target",
            pin,
            data=self.call("send", "archive", B, groups),
        )
        before = Path(other).read_bytes()
        self.seed()
        packet = self.call(*self.send, "--cached")
        cache = ("--cache-store", "archive", other)
        self.call(*self.accept, *cache, "--target", pin, data=packet, fail=True)
        self.call(*self.accept, *cache, "--target", self.tip, data=self.call(*self.send), fail=True)
        self.call(*self.show, "--target", self.start)
        ack = self.call(*self.accept, *cache, "--target", self.tip, data=packet)
        self.assertEqual(json.loads(ack)["groups"], 4)
        self.assertEqual(ack, self.call(*self.accept, *cache, "--target", self.tip, data=packet))
        report = json.loads(self.call(*self.show, "--target", self.tip, "--since", self.start))
        self.assertEqual(report["findings"]["conflict"], "yes")
        self.assertEqual(Path(other).read_bytes(), before)
        self.call("show", "archive", A, other, "release.ready", "--target", pin)

    def test_cache_store_requires_one_existing_consistent_source(self):
        other = str(Path(self.db).with_name("other.db"))
        cache = ("--cache-store", "archive", other)
        packet = self.call("send", "release", B, LAST, "--cached")
        for opts in (
            cache,
            (*cache, *cache),
            (*cache, "--cache", B),
            ("--cache-store", "archive", "-"),
            ("--cache-store", "archive"),
        ):
            self.call(*self.accept, *opts, "--target", self.tip, data=packet, fail=True)
            self.assertFalse(Path(other).exists())
            self.assertFalse(Path(self.db).exists())
        policy, _ = parse(Path(A).read_text())
        JournalStore(other, policy, "different")
        self.call(*self.accept, *cache, "--target", self.tip, data=packet, fail=True)
        self.assertFalse(Path(self.db).exists())

    def test_show_does_not_create_store_and_ambiguous_inputs_are_rejected(self):
        self.call(*self.show, "--target", self.tip, fail=True)
        self.assertFalse(Path(self.db).exists())
        self.call("pin", "release", "-", "-", fail=True)
        self.call("pin", "release", A, "-", data=b"null", fail=True)
        self.call(
            "pin",
            "release",
            A,
            "-",
            data=b'[{"kind":"gap","kind":"commit","events":[]}]',
            fail=True,
        )
        self.call(*self.send, "--since", self.start, fail=True)
        self.call(*self.accept, "--cache", "-", "--target", self.tip, fail=True)
        self.call(*self.accept, "--target", self.tip, "--target", self.start, fail=True)
        self.call(*self.accept, fail=True)
        self.assertFalse(Path(self.db).exists())

    def test_watch_multiple_goals_recovers_from_saved_publications(self):
        watch = ("watch", "release", A, self.db, "release.ready", "blocker")
        args = ("--since", self.start, "--target", self.tip)
        self.call(*watch, *args, fail=True)
        self.assertFalse(Path(self.db).exists())
        self.seed()
        self.call(*watch, *args, fail=True)
        self.call(*self.accept, "--target", self.tip, data=self.call(*self.send))
        row = json.loads(self.call(*watch, *args))
        self.assertEqual(set(row["answers"]), {"release.ready", "blocker"})
        self.assertEqual(row["answers"]["release.ready"]["findings"]["returned"], "yes")
        self.assertEqual(row["answers"]["blocker"]["before"], "unknown")
        self.assertEqual(row["events"], 2)
        self.assertEqual(json.loads(self.call(*watch, "--target", self.tip))["events"], 4)
        self.call(*watch, "blocker", *args, fail=True)
        self.call(*watch, "!blocker", *args, fail=True)
        self.call(*watch, *args, "--since", self.start, fail=True)
        self.call(*watch, "--target", self.tip, "--since", "0" * 64, fail=True)
        self.assertEqual(row, json.loads(self.call(*watch, *args)))
        for mode in ("auto", "incremental", "batch"):
            actual = self.call(*watch, *args, "--strategy", mode)
            self.assertEqual(row, json.loads(actual))
        self.call(*watch, *args, "--strategy", "other", fail=True)
        self.call(*watch, *args, "--strategy", "auto", "--strategy", "batch", fail=True)
