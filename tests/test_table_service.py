"""Exercise the warm-service replay without starting a server or opening a socket."""

import socket
import unittest
from collections import Counter
from contextlib import nullcontext
from dataclasses import replace
from http.client import NotConnected
from pathlib import Path
from unittest.mock import MagicMock, patch

from experiments.contracts.scenarios import PINS, files, fixture, plans
from experiments.tables import service


class TableService(unittest.TestCase):
    def test_paired_checked_reads_and_setups(self):
        calls = Counter()

        def evaluate(source, facts):
            calls[source] += 1
            return fixture(source, facts)

        with patch.object(service, "_service", return_value=nullcontext(evaluate)) as launch:
            report = service.measure(None)
        self.assertEqual(launch.call_count, 2)
        self.assertEqual((report["histories"], report["repeats"]), (72, 4))
        for row, version in zip(report["rows"], PINS, strict=True):
            self.assertEqual(row["version"], version)
            # One service probe, three compilations, one warm-up and four passes.
            self.assertEqual(calls[files()[PINS[version]["rego"]]], 1 + 3 * 54 + 1 + 4 * 72)
            for key in ("median_ns", "p95_ns", "repeat_median_ns"):
                self.assertEqual(set(row[key]), {"opa", "prepared"})
            self.assertEqual([len(v) for v in row["repeat_median_ns"].values()], [4, 4])

    def test_rejects_changed_labels(self):
        trial = replace(next(plans()), expected=[])
        with self.assertRaisesRegex(ValueError, "labels"):
            service._row(trial.version, [trial], files(), fixture)

    def test_closed_socket_cannot_reconnect(self):
        child, path = MagicMock(), MagicMock()
        child.poll.return_value = None
        path.stat.return_value.st_mode = 0o600
        with (
            patch.object(socket, "socket") as create,
            patch.object(socket, "create_connection") as tcp,
        ):
            client = service._connect(child, path)
            create.assert_called_once_with(socket.AF_UNIX, socket.SOCK_STREAM)
            client.close()
            with self.assertRaises(NotConnected):
                service._query(client, {})
            tcp.assert_not_called()

    def test_rejects_nonpersistent_or_invalid_responses(self):
        client = MagicMock()
        response = client.getresponse.return_value.__enter__.return_value
        response.version, response.status = 11, 200
        response.will_close = True
        response.read.return_value = b'{"result":[{}]}'
        with self.assertRaisesRegex(ValueError, "persistent"):
            service._query(client, {})
        response.will_close = False
        for status, body in (
            (200, b'{"result":[]}'),
            (200, b" " * 4097),
            (500, b'{"result":[{}]}'),
        ):
            response.status, response.read.return_value = status, body
            with self.assertRaisesRegex(ValueError, "decision row"):
                service._query(client, {})

    def test_private_server_closes_on_policy_mismatch(self):
        with (
            patch.object(service.subprocess, "Popen") as launch,
            patch.object(service, "_connect") as connect,
            self.assertRaisesRegex(ValueError, "policy differs"),
        ):
            child = launch.return_value.__enter__.return_value
            child.poll.return_value = None
            with service._service(Path(__file__), b"source") as evaluate:
                command = launch.call_args.args[0]
                folder = Path(launch.call_args.kwargs["cwd"])
                self.assertEqual(launch.call_args.kwargs["env"], {})
                self.assertIn("--skip-version-check", command)
                self.assertEqual(command[command.index("--addr") + 1], f"unix://{folder}/opa.sock")
                self.assertEqual(command[command.index("--unix-socket-perm") + 1], "600")
                evaluate(b"changed", {})
        connect.return_value.close.assert_called_once()
        child.terminate.assert_called_once()
        child.wait.assert_called_once()
        self.assertFalse(folder.exists())
