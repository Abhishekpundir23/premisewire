"""Run the local Python sender against real Node receivers, including a lost reply."""

import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

from examples.receiver_pipe import _probe, run
from premisewire.protocol import decode
from premisewire.review_exchange import ReviewExchange


def _supported():
    node = shutil.which("node")
    return (
        os.name == "posix"
        and node
        and not subprocess.run(
            [node, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires POSIX pipes and node:sqlite")
class ReceiverPipe(unittest.TestCase):
    def test_both_envelopes_check_the_live_authority_for_every_read(self):
        confirm = ReviewExchange.confirm

        def record(source, request, probe, **inputs):
            probes.append(decode(probe))
            return confirm(source, request, probe, **inputs)

        for encoding in ("json", "a2a"):
            with self.subTest(encoding=encoding), patch.object(ReviewExchange, "confirm", record):
                probes = []
                self.assertEqual(
                    run(encoding),
                    dict(
                        encoding=encoding,
                        initial_read_verified=True,
                        interrupted_read_withheld=True,
                        withdrawal_retry_acknowledged=True,
                        historical_receipt_preserved=True,
                    ),
                )
                # One acceptance, one successful read and one interrupted read.
                self.assertEqual(len(probes), 3)
                self.assertEqual(len({p["id"] for p in probes}), 1)
                self.assertEqual(len({p["nonce"] for p in probes}), 3)
                for packet in probes:
                    self.assertEqual(set(packet), {"format", "id", "nonce"})

    def test_interrupted_probe_never_becomes_a_complete_request(self):
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as stream:
            with os.fdopen(writer, "wb") as pipe:
                pipe.write(b'{"format":')
            with self.assertRaises(ValueError):
                _probe(stream)
