"""Run the two commands against the same canonical packets as the SQLite demo."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.build_followup_demo import create
from premisewire import cli


class FollowupCLI(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory())) / "Private"
        create(self.directory, "together")
        d = self.path
        series = d("start"), d("final")
        self.base = ["--left", *series, "--right", *series, "--expect", d("context")]
        for key in ("explanation", "previous", "grant", "record"):
            self.base.extend(["--" + key, d(key)])
        self.next = []
        for key in ("plan", "next-grant", "next-record"):
            self.next.extend(["--" + key, d(key)])

    def path(self, name):
        return str(self.directory / f"{name}.json")

    def call(self, *extra, answer=False, error=False, stdin=b""):
        command = "answer-build-followup" if answer else "plan-build-followup"
        args = [command, *self.base, *(self.next if answer else []), *extra]
        errors = StringIO()
        with TextIOWrapper(BytesIO(stdin)) as source, TextIOWrapper(BytesIO()) as output:
            with patch("sys.stdin", source), redirect_stdout(output), redirect_stderr(errors):
                status = cli.main(args)
            output.flush()
            data = output.buffer.getvalue()
        self.assertEqual(status, 2 if error else 0, errors.getvalue())
        self.assertEqual(bool(errors.getvalue()), error)
        self.assertNotIn("Private", errors.getvalue())
        if error:
            self.assertFalse(data)
        return data

    def test_issue_verify_and_explain(self):
        for name, answer, words in (
            ("plan", False, b"right desk"),
            ("answer", True, b"saved together"),
        ):
            packet = Path(self.path(name)).read_bytes()
            self.assertEqual(self.call(answer=answer), packet)
            self.assertEqual(self.call("--verify", "-", answer=answer, stdin=packet), packet)
            text = self.call("--verify", self.path(name), "--text", answer=answer)
            self.assertIn(words, text)
            self.assertIn(b"does not authorize", text)
            self.assertNotIn(b"Private", text)
            self.assertNotIn(b"release", text.splitlines()[0])
            self.call("--verify", "-", answer=answer, stdin=packet + b"\n", error=True)
            self.call("--verify", "-", answer=answer, stdin=b"x" * 4097, error=True)

    def test_reject_unavailable_record_and_ambiguous_flags(self):
        self.call("--next-grant", self.path("grant"), answer=True, error=True)
        self.call("--next-gr", self.path("grant"), answer=True, error=True)
        self.call("--grant", self.path("grant"), error=True)
        Path(self.path("next-record")).unlink()
        self.call(answer=True, error=True)
        self.base[-1] = "-"
        self.call(answer=True, error=True)
        self.call("--verify", "-", error=True)
        self.assertEqual(
            self.call(stdin=Path(self.path("record")).read_bytes()),
            Path(self.path("plan")).read_bytes(),
        )

    def test_changed_permission_stops_before_next_read(self):
        read = cli._read_bytes
        for key in ("grant", "next-grant"):
            calls = []

            def change(path, limit, key=key, calls=calls):
                calls.append(path)
                if path == self.path(key) and self.path("record") in calls:
                    return b"{}"
                return read(path, limit)

            with patch.object(cli, "_read_bytes", change):
                self.call(answer=True, error=True)
            self.assertIn(self.path("record"), calls)
            self.assertNotIn(self.path("next-record"), calls)

    def test_all_demo_branches_including_gap(self):
        for scenario, expected in (
            ("before", "same"),
            ("after", "different"),
            ("gap", "uncertain"),
        ):
            answer = create(self.directory / scenario, scenario)
            self.assertEqual(answer["updated"]["evidence"], expected)
            self.assertEqual(answer["updated"]["verdict"], "same")
            self.assertEqual(
                (self.directory / scenario / "plan.json").read_bytes(),
                Path(self.path("plan")).read_bytes(),
            )
