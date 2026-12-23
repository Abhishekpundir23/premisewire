"""Check file selection, live observations and output privacy for a two-answer review."""

import sqlite3
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from examples.build_answer_demo import record_worker
from examples.build_reopen_demo import SCENARIOS, create
from experiments.build_reopen.__main__ import inputs
from experiments.build_reopen.cases import cases
from premisewire import (
    WireError,
    bookmark_build_followup_journals,
    build_reopen_journals,
    cli,
    refresh_build_followup_journals,
)
from premisewire.protocol import decode


def file(d, stem):
    return (d / (stem + ".json")).read_bytes()


def journals(d):
    series = [decode(file(d, stem)) for stem in ("start", "final")]
    args = (
        d / "journal.sqlite",
        d / "next-journal.sqlite",
        *(file(d, key) for key in ("answer", "plan", "previous", "explanation")),
        series,
        series,
    )
    opts = dict(
        expected=decode(file(d, "context")),
        bookmark=decode(file(d, "bookmark")),
        authority=lambda: decode(file(d, "authority")),
    )
    return args, opts


class ReopenFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory())) / "Private approvals"
        cls.root.mkdir()
        cls.results = {key: create(cls.root / key, key) for key in SCENARIOS}

    def call(self, scenario, *extra, accept=False, fail=False, stdin=b"", **paths):
        d = self.root / scenario

        def path(key):
            return str(d / (key + ".json"))

        series = [path("start"), path("final")]
        action = "bookmark-build-followup" if accept else "refresh-build-followup"
        args = [action, "--left", *series, "--right", *series]
        files = dict(
            expect=path("context"),
            authority=path("saved-authority" if accept else "authority"),
            journal=str(d / ("left.sqlite" if accept else "journal.sqlite")),
            next_journal=str(d / ("right.sqlite" if accept else "next-journal.sqlite")),
        )
        for key in ("explanation", "plan", "previous", "answer"):
            files[key] = path(key)
        if not accept:
            files["bookmark"] = path("bookmark")
        for k, v in dict(files, **paths).items():
            args.extend(["--" + k.replace("_", "-"), v])
        err = StringIO()
        with TextIOWrapper(BytesIO(stdin)) as source, TextIOWrapper(BytesIO()) as out:
            with patch("sys.stdin", source), redirect_stderr(err), redirect_stdout(out):
                code = cli.main([*args, *extra])
            out.flush()
            data = out.buffer.getvalue()
        self.assertEqual(code, 2 if fail else 0, err.getvalue())
        self.assertEqual(bool(err.getvalue()), fail)
        if fail:
            self.assertEqual(data, b"")
        self.assertNotIn("Private", err.getvalue())
        self.assertNotIn(b"Private", data)
        return data

    def test_accept_and_verify_every_demo_branch(self):
        expected = dict(
            current="current",
            renewed="current",
            first="replan",
            gap="replaced",
            corrected="replaced",
            missing="unavailable",
            swapped="unavailable",
            recaptured="recaptured",
            **{"withdrawn-first": "withdrawn", "withdrawn-second": "withdrawn"},
        )
        self.assertEqual({key: r["status"] for key, r in self.results.items()}, expected)
        for name in SCENARIOS:
            d = self.root / name
            self.assertEqual(self.call(name, accept=True), file(d, "bookmark"))
            self.assertEqual(self.call(name), file(d, "refresh"))
            self.assertEqual(
                self.call(name, "--verify", "-", stdin=file(d, "refresh")), file(d, "refresh")
            )
        self.assertFalse((self.root / "missing" / "next-journal.sqlite").exists())
        self.assertEqual(self.results["gap"]["current"]["updated"]["evidence"], "uncertain")
        self.assertEqual(self.results["corrected"]["current"]["updated"]["evidence"], "different")

    def test_reject_malformed_files_and_withhold_stale_reply(self):
        self.call("current", "--answer", "Private", fail=True)
        self.call("current", "--ans", "Private", fail=True)
        for key in ("authority", "journal", "next_journal"):
            self.call("current", **{key: "-"}, fail=True)
        self.call("current", plan="-", answer="-", fail=True)
        self.call("current", answer="-", stdin=b"x" * 4097, fail=True)
        self.call("current", bookmark="-", stdin=b'{"a":1,"a":2}', fail=True)
        self.call("current", bookmark="-", stdin=b"{}", fail=True)
        self.call("first", "--verify", "-", stdin=file(self.root / "current", "refresh"), fail=True)
        self.call("current", "--verify", "-", stdin=b"x" * 4097, fail=True)
        self.call("current", authority="Private-absent", fail=True)
        self.call("current", accept=True, journal="Private-absent", fail=True)

    def test_display_text_omits_grants_and_stale_results(self):
        for name, phrase in [
            ("first", b"not opened"),
            ("corrected", b"different"),
            ("withdrawn-second", b"No current finding"),
            ("gap", b"uncertain"),
        ]:
            text = self.call(name, "--text")
            self.assertIn(phrase, text)
            self.assertIn(b"does not authorize", text)
            self.assertNotIn(b".sqlite", text)
            self.assertNotIn(b"revision", text)
            self.assertNotIn(b"histories are the same", text)

    def test_skipped_paths_are_never_resolved(self):
        for name in ("first", "withdrawn-first", "withdrawn-second", "recaptured", "swapped"):
            args, opts = journals(self.root / name)
            second = Mock()
            second.__fspath__ = Mock(side_effect=RuntimeError("unexpected path access"))
            first = second if name.startswith("withdrawn") or name == "recaptured" else args[0]
            if name == "swapped":
                first = args[0].with_name("absent.sqlite")
            result = refresh_build_followup_journals(first, second, *args[2:], **opts)
            self.assertEqual(result["status"], self.results[name]["status"])
            second.__fspath__.assert_not_called()

    def test_replacing_first_journal_during_second_approval_blocks_second_read(self):
        d = Path(self.enterContext(TemporaryDirectory()))
        args, opts = journals(self.root / "current")
        first = d / "qa.sqlite"
        copyfile(args[0], first)
        checks = []

        def authority():
            checks.append(1)
            if len(checks) == 2:
                first.rename(d / "archived.sqlite")
                copyfile(args[0], first)
            return opts["authority"]()

        with patch.object(
            build_reopen_journals, "_project", wraps=build_reopen_journals._project
        ) as reader:
            with self.assertRaises(WireError):
                refresh_build_followup_journals(first, *args[1:], **dict(opts, authority=authority))
        self.assertEqual(reader.call_count, 1)

    def test_both_sqlite_monitors_survive_through_final_approval(self):
        for index in (0, 1):
            d = Path(self.enterContext(TemporaryDirectory()))
            args, opts = journals(self.root / "current")
            active = d / "worker.sqlite"
            copyfile(args[index], active)
            args = list(args)
            args[index] = active
            with closing(sqlite3.connect(active)) as writer:
                self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                writer.execute("PRAGMA wal_autocheckpoint=0")
                before = active.read_bytes()
                approvals = []

                def sample(approvals=approvals, writer=writer, opts=opts):
                    approvals.append(1)
                    if len(approvals) == 4:
                        writer.execute("CREATE TABLE change_marker(id INTEGER)")
                        writer.commit()
                    return opts["authority"]()

                with self.assertRaises(WireError):
                    refresh_build_followup_journals(*args, **dict(opts, authority=sample))
                self.assertEqual(len(approvals), 4)
                self.assertEqual(active.read_bytes(), before)

    def test_two_queries_for_one_journal_reuse_one_monitor(self):
        case = next(c for c in cases() if c["name"] == "chain-before")
        d = Path(self.enterContext(TemporaryDirectory()))
        path = d / "both.sqlite"
        target = record_worker(path, "left", case["series"][1])
        pair = case["old"]["authority"]
        for side in ("first", "second"):
            pair[side]["permission"]["target"] = target
        options = dict(expected=case["host"], authority=lambda: pair)
        args = (path, path, *inputs(case))
        saved = bookmark_build_followup_journals(*args, **options)
        with patch.object(
            build_reopen_journals, "_monitor", wraps=build_reopen_journals._monitor
        ) as monitor:
            result = refresh_build_followup_journals(*args, **options, bookmark=saved)
        monitor.assert_called_once_with(path)
        self.assertEqual(result["current"], case["old"]["answer"])
