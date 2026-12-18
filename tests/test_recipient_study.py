"""Local recipient interoperability. A late or misrouted notice loses the first read."""

import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.review_tool_demo import _write_case
from experiments.recipients import _run, benchmark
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


class StudyControls(unittest.TestCase):
    def test_numeric_zero_fails_the_typed_report_check(self):
        read = ReviewExchange.read

        def wrong_type(receiver, *args, **kwargs):
            result = read(receiver, *args, **kwargs)
            result[1]["after"] = 0
            return result

        with TemporaryDirectory() as tmp, patch.object(ReviewExchange, "read", wrong_type):
            root = Path(tmp)
            original = _write_case(root / "original", "mira")
            with self.assertRaisesRegex(ValueError, "wrong report fields"):
                _run(root / "copy", original, "control", "json", "python")


@unittest.skipUnless(_supported(), "requires POSIX pipes and node:sqlite")
class RecipientStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = benchmark(details=True)
        cls.rows = {name: arms["json"]["python"] for name, arms in cls.result["details"].items()}

    def test_all_arms_match_and_keep_historical_receipts(self):
        self.assertEqual(self.result["cases"], 12)
        self.assertEqual(len(self.rows), 12)
        self.assertEqual(self.result["fields"][0]["after"], "supported")
        self.assertIs(self.result["fields"][1]["after"], False)
        for encoding, size in (("json", 111), ("a2a", 243)):
            for peer in ("python", "node"):
                with self.subTest(encoding=encoding, peer=peer):
                    self.assertEqual(
                        self.result["methods"][encoding][peer],
                        dict(
                            arrivals=10,
                            probes=24,
                            returned=8,
                            stale=2,
                            fields_checked=16,
                            notices=9,
                            acks=9,
                            rejected=1,
                            retries=2,
                            withdrawn=7,
                            pending=0,
                            offer_bytes=12 * size,
                            receipt_recovered=1,
                        ),
                    )
                    for name, arms in self.result["details"].items():
                        row = arms[encoding][peer]
                        self.assertEqual(row, dict(self.rows[name], offer_bytes=size))
                        self.assertIs(row["receipt"], row["accept"] == "accepted")
                        self.assertEqual(row["probes"], row["contacted"].count("1"))
                        self.assertNotEqual(row["second"], "stale")
                        self.assertEqual(row["pending"], 0)

    def test_when_the_withdrawal_arrives(self):
        for name, mask in (("before_arrival", "000"), ("during_accept", "100")):
            row = self.rows[name]
            self.assertEqual(row["contacted"], mask)
            self.assertEqual(row["phases"], ["withdrawn", "missing", "missing"])
            self.assertFalse(row["receipt"])
            self.assertEqual(row["returned"], 0)
        row = self.rows["during_read"]
        self.assertEqual(row["contacted"], "110")
        self.assertEqual(row["phases"], ["confirmed", "withdrawn", "withdrawn"])
        self.assertTrue(row["receipt"])
        self.assertEqual(row["returned"], 0)
        for name in ("late", "wrong_task"):
            row = self.rows[name]
            self.assertEqual(row["phases"], ["confirmed", "confirmed", "withdrawn"])
            self.assertEqual((row["first"], row["second"]), ("stale", "held"))
            self.assertEqual(row["rejected"], int(name == "wrong_task"))

    def test_lost_replies_recover_without_duplicate_records(self):
        for name in ("lost_ack", "wrong_task"):
            row = self.rows[name]
            self.assertEqual((row["notices"], row["acks"], row["retries"]), (2, 2, 1))
            self.assertEqual(row["withdrawn"], 1)
        self.assertEqual(self.rows["lost_ack"]["contacted"], "100")
        self.assertEqual(self.rows["lost_arrival"], dict(self.rows["control"], receipt_recovered=1))
        self.assertEqual(self.rows["control"]["returned"], 2)

    def test_both_authorities_and_a_fresh_reply_are_required(self):
        for name, path in (("replay", "replayed"), ("offline", "offline")):
            row = self.rows[name]
            self.assertEqual(row["phases"], ["confirmed", path, "confirmed"])
            self.assertEqual((row["first"], row["second"]), ("held", "current"))
        for name, path, final in (
            ("producer_update", "producer_refused", "withdrawn"),
            ("recipient_update", "changed", "changed"),
        ):
            row = self.rows[name]
            self.assertEqual(row["contacted"], "110")
            self.assertEqual(row["phases"], ["confirmed", path, final])
            self.assertEqual(row["returned"], 0)
            self.assertEqual(row["notices"], int(name == "producer_update"))
