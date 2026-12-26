"""The journal owner serves one pinned question without accepting a path from a peer."""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from examples.build_refresh_demo import create
from premisewire import (
    WireError,
    answer_build_read,
    build_worker,
    canonical,
    cli,
    serve_build_worker,
)

UNIX = os.name == "posix" and hasattr(socket, "AF_UNIX")


def raw(doc):
    return canonical(doc).encode()


def request(state, nonce="f" * 64):
    return raw(
        dict(
            format="premisewire/build-read/1",
            authority=sha256(raw(state)).hexdigest(),
            nonce=nonce,
        )
    )


class ArchiveReadTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.active = self.root / "private"
        create(self.active, "corrected")
        self.journal = self.active / "active.sqlite"

        def read(name):
            return json.loads((self.active / f"{name}.json").read_bytes())

        self.left = [read(x) for x in ("start", "unit", "final")]
        self.inputs = (
            self.active.joinpath("explanation.json").read_bytes(),
            self.left,
            self.left[::2],
        )
        self.expected = read("context")
        self.authority = read("authority")
        self.reader = Mock(return_value=self.authority)
        self.query = request(self.authority)

    def answer(self, data):
        return answer_build_read(
            data, self.journal, *self.inputs, expected=self.expected, authority=self.reader
        )

    def test_only_positions_and_request_binding_leave_the_worker(self):
        for packet in (self.query, request(self.authority, "a" * 64)):
            with patch.object(
                build_worker, "read_build_publications", wraps=build_worker.read_build_publications
            ) as lookup:
                reply = self.answer(packet)
            lookup.assert_called_once()
            self.assertEqual(self.reader.call_count, 2)
            self.reader.reset_mock()
            self.assertEqual(
                reply,
                raw(
                    dict(
                        format="premisewire/build-read-result/1",
                        request=sha256(packet).hexdigest(),
                        first=[1, 1],
                    )
                ),
            )

    def test_invalid_inputs_fail_before_permission_or_journal_access(self):
        doc = json.loads(self.query)
        for packet in (
            b"",
            None,
            bytearray(self.query),
            b"X" * 513,
            b"\xff",
            b" ",
            self.query + b"\n",
            self.query + self.query,
            b'{"nonce":"a",' + self.query[1:],
            b"[]",
            raw(dict(doc, journal=str(self.journal))),
            raw(dict(doc, archive="release")),
            raw(dict(doc, generation=1)),
            raw(dict(doc, nonce="f" * 63)),
            raw(dict(doc, nonce="F" * 64)),
            raw(dict(doc, nonce=True)),
            raw(dict(doc, authority="1" * 64 + "\n")),
            raw(dict(doc, format="premisewire/build-read/2")),
        ):
            with self.subTest(packet=packet), self.assertRaises(WireError):
                self.answer(packet)
        self.reader.assert_not_called()

    def test_stale_generation_target_or_context_cannot_even_stat_the_journal(self):
        original = self.authority
        grant, permit = original["grant"], original["permission"]
        for state in (
            dict(original, generation=3),
            dict(original, context="e" * 64),
            dict(original, grant=None, permission=None),
            dict(original, permission=dict(permit, target="e" * 64)),
            dict(original, permission=dict(permit, archive="another")),
            dict(original, grant=dict(grant, revision=3)),
            dict(original, grant=dict(grant, record="a" * 64)),
            dict(original, generation=False),
        ):
            self.reader.return_value = state
            with patch.object(build_worker, "_monitor") as monitor:
                with self.assertRaises(WireError):
                    self.answer(self.query)
                monitor.assert_not_called()

    def test_fresh_match_to_withdrawn_or_unrelated_authority_does_not_grant_access(self):
        a = self.authority
        for state in (
            dict(a, grant=None, permission=None),
            dict(a, context="f" * 64),
            dict(
                a,
                grant=dict(a["grant"], explanation="b" * 64),
                permission=dict(a["permission"], explanation="b" * 64),
            ),
        ):
            self.reader.return_value = state
            with patch.object(build_worker, "_monitor") as monitor:
                with self.assertRaises(WireError):
                    self.answer(request(state))
                monitor.assert_not_called()

    def test_reject_wrong_record_or_wrong_target_even_under_fresh_authority(self):
        a = self.authority
        for state in (
            dict(a, grant=dict(a["grant"], record="b" * 64)),
            dict(a, permission=dict(a["permission"], target="a" * 64)),
        ):
            self.reader.return_value = state
            with self.assertRaises(WireError):
                self.answer(request(state))
            self.assertEqual(self.reader.call_count, 2)
            self.reader.reset_mock()

    def test_missing_record_never_discloses_a_path_or_skips_closing_check(self):
        self.journal = self.active / "private database"
        with self.assertRaises(WireError) as error:
            self.answer(self.query)
        self.assertNotIn("private", str(error.exception))
        self.assertEqual(self.reader.call_count, 2)
        self.assertFalse(self.journal.exists())

    def test_an_in_place_change_to_authority_is_seen(self):
        def sample():
            if self.reader.call_count == 2:
                self.authority["generation"] += 1
            return self.authority

        self.reader.side_effect = sample
        with self.assertRaises(WireError):
            self.answer(self.query)

    def test_closing_error_fails_without_an_extra_read(self):
        for closing_sample in (
            None,
            OSError("private"),
            dict(self.authority, grant=None, permission=None),
        ):
            self.reader.side_effect = [self.authority, closing_sample]
            with self.assertRaises(WireError) as error:
                self.answer(self.query)
            self.assertNotIn("private", str(error.exception))
            self.assertEqual(self.reader.call_count, 2)
            self.reader.reset_mock()

    def test_historical_changes_during_either_callback_cannot_send_positions(self):
        original = self.left.copy()
        for step in (1, 2):

            def sample(step=step):
                if self.reader.call_count == step:
                    self.left.insert(1, self.left[0])
                return self.authority

            self.reader.reset_mock()
            self.reader.side_effect = sample
            with self.assertRaises(WireError):
                self.answer(self.query)
            self.left[:] = original

    def test_journal_replaced_during_closing_sample(self):
        def sample():
            if self.reader.call_count == 2:
                (self.active / "release.sqlite").replace(self.journal)
            return self.authority

        self.reader.side_effect = sample
        with self.assertRaises(WireError):
            self.answer(self.query)

    def test_wal_only_write_during_closing_sample(self):
        with closing(sqlite3.connect(self.journal)) as writer:
            self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            writer.execute("PRAGMA wal_autocheckpoint=0")
            before = self.journal.read_bytes()

            def sample():
                if self.reader.call_count == 2:
                    with closing(sqlite3.connect(self.active / "release.sqlite")) as other:
                        other.backup(writer)
                return self.authority

            self.reader.side_effect = sample
            with self.assertRaises(WireError):
                self.answer(self.query)
            self.assertEqual(self.journal.read_bytes(), before)


@unittest.skipUnless(UNIX, "needs local Unix sockets")
class ChannelTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="/tmp")))
        self.path = self.root / "private.sock"
        self.query = request({"example": 1})
        self.handler = Mock(return_value=b"reply")

    @contextmanager
    def listening(self, requests=1, timeout=3):
        ready = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(
                serve_build_worker,
                self.path,
                self.handler,
                requests=requests,
                timeout=timeout,
                ready=ready.set,
            )
            self.assertTrue(ready.wait(3))
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            yield
            task.result(timeout=5)
        self.assertFalse(self.path.exists())

    def exchange(self, *chunks, finish=True):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.settimeout(4)
            peer.connect(str(self.path))
            for chunk in chunks:
                peer.sendall(chunk)
            if finish:
                peer.shutdown(socket.SHUT_WR)
            with peer.makefile("rb") as stream:
                return stream.read(513)

    def test_bad_frames_cost_one_slot_each_and_never_dispatch_a_prefix(self):
        # The client's four-second read must expire before the worker's idle timeout.
        with self.listening(5, timeout=6):
            for data in (b"", self.query + b"\n", self.query * 2):
                self.assertEqual(self.exchange(data), b"")
            # Byte 513 is enough to reject this frame. Leave the write side
            # open so shutdown cannot race the worker closing the socket on macOS.
            self.assertEqual(self.exchange(self.query.ljust(513), finish=False), b"")
            self.assertEqual(self.exchange(self.query[:10], self.query[10:]), b"reply")
        self.handler.assert_called_once_with(self.query)

    def test_no_eof_no_lookup(self):
        with self.listening(timeout=0.3):
            self.assertEqual(self.exchange(self.query, finish=False), b"")
        self.handler.assert_not_called()

    def test_deadline_prevents_late_dispatch_and_late_disclosure(self):
        for during in (False, True):
            with (
                self.listening(timeout=2),
                patch("premisewire.build_channel.monotonic", return_value=0) as clock,
            ):

                def expire(data):
                    clock.return_value = 3
                    return b"private"

                if during:
                    self.handler.side_effect = expire
                    self.assertEqual(self.exchange(self.query), b"")
                else:
                    with patch("premisewire.build_channel._request", side_effect=expire):
                        self.assertEqual(self.exchange(self.query), b"")
            self.assertEqual(self.handler.call_count, int(during))

    def test_channel_checks_survive_parent_permission_changes_and_socket_replacement(self):
        with self.listening(2):
            self.root.chmod(0o750)
            try:
                self.assertEqual(self.exchange(self.query), b"")
            finally:
                self.root.chmod(0o700)
            self.handler.assert_not_called()

            def replace(request):
                self.path.unlink()
                self.path.write_text("another owner")
                return b"never send this"

            self.handler.side_effect = replace
            self.assertEqual(self.exchange(self.query), b"")
            self.assertEqual(self.path.read_text(), "another owner")
            self.path.unlink()

    def test_unavailable_worker_and_bad_handler_results_disclose_nothing(self):
        self.handler.side_effect = [
            WireError("private"),
            OSError("private"),
            b"x" * 513,
            None,
            b"ok",
        ]
        with self.listening(5):
            for _ in range(4):
                self.assertEqual(self.exchange(self.query), b"")
            self.assertEqual(self.exchange(self.query), b"ok")

    def test_idle_timeout_leaves_no_socket(self):
        with self.assertRaises(WireError) as error:
            serve_build_worker(self.path, self.handler, timeout=0.01)
        self.assertNotIn("private", str(error.exception))
        self.assertFalse(self.path.exists())

    def test_refuse_wrong_directory_or_ambiguous_limits(self):
        link = self.root / "link"
        link.symlink_to(self.root, target_is_directory=True)
        shared = self.root / "shared"
        shared.mkdir()
        shared.chmod(0o755)
        for invalid in (
            Path("relative.sock"),
            self.root / ".." / "x",
            link / "x",
            shared / "x",
            self.root / ("x" * 104),
            self.root / "private\0sock",
        ):
            ready = Mock()
            with self.assertRaises(WireError):
                serve_build_worker(invalid, self.handler, timeout=0.01, ready=ready)
            ready.assert_not_called()
        for options in (
            dict(requests=True),
            dict(requests=0),
            dict(requests=257),
            dict(timeout=float("nan")),
            dict(timeout=0),
            dict(timeout=31),
            dict(timeout=True),
        ):
            with self.assertRaises(WireError):
                serve_build_worker(self.path, self.handler, **options)

    def test_never_unlink_preexisting_file_or_replacement(self):
        self.path.write_text("original")
        with self.assertRaises(WireError):
            serve_build_worker(self.path, self.handler, timeout=0.01)
        self.assertEqual(self.path.read_text(), "original")
        self.path.unlink()

        def replaced():
            self.path.unlink()
            self.path.write_text("replacement")

        with self.assertRaises(WireError):
            serve_build_worker(self.path, self.handler, ready=replaced, timeout=0.01)
        self.assertEqual(self.path.read_text(), "replacement")

    def test_cli_rejects_ambiguous_flags_and_missing_inputs_privately(self):
        d = self.root / "private"
        create(d, "current")
        common = [
            "serve-build",
            "--left",
            d / "start.json",
            d / "unit.json",
            d / "final.json",
            "--right",
            d / "start.json",
            d / "final.json",
            "--expect",
            d / "context.json",
            "--explanation",
            d / "explanation.json",
            "--authority",
            d / "authority.json",
            "--journal",
            d / "active.sqlite",
            "--channel",
            self.path,
        ]
        args = list(map(str, common))
        invalid = [
            args + extra
            for extra in (
                ["--timeout-ms", "0"],
                ["--requests", "257"],
                ["--channel", "private"],
                ["--timeout-ms", "1", "--timeout-ms", "2"],
                ["--journal", "private"],
                ["--verify", "private"],
                ["--requests", "private"],
            )
        ]
        for key in ("--journal", "--channel", "--authority"):
            changed = args.copy()
            changed[args.index(key) + 1] = "-"
            invalid.append(changed)
        for argv in invalid:
            with redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(cli.main(argv), 2)
            self.assertNotIn("private", err.getvalue())
            self.assertEqual(out.getvalue(), "")
            self.assertFalse(self.path.exists())

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_installed_cli_and_node_reopen_the_original_and_corrected_records(self):
        proc = subprocess.run(
            [sys.executable, "-m", "examples.build_worker_demo", "--json"],
            capture_output=True,
            check=True,
            timeout=55,
        )
        self.assertEqual(proc.stderr, b"")
        report = json.loads(proc.stdout)
        self.assertTrue(report["old_rejected"])
        for name, status, evidence, count in (
            ("original", "current", "same", 2),
            ("corrected", "replaced", "different", 3),
            ("offline", "unavailable", None, 1),
            ("withdrawn", "withdrawn", None, 0),
        ):
            self.assertEqual(report[name], dict(status=status, evidence=evidence, requests=count))
