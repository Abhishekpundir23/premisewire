"""Verify actual stdio traffic and the job-derived, single-note projection."""

import subprocess
import sys
import unittest
from hashlib import sha256
from unittest.mock import patch

from experiments import review_tool as study
from premisewire import canonical
from premisewire.protocol import decode


def _length(message):
    return len(canonical(message).encode()) + 1  # A single stdio line including LF.


class ReviewToolStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wire = subprocess.check_output(
            [sys.executable, "-m", "experiments.review_tool", "--details"], timeout=45
        )
        cls.report = decode(cls.wire)
        cls.rows = cls.report["details"]
        cls.notes = {row["result"]["id"]: row["result"] for row in cls.rows}

    def test_first_events_and_unresolved_notes(self):
        self.assertEqual(self.report["history"], "PPF-PFFP")
        self.assertEqual(self.report["matches"], len(self.notes))
        self.assertEqual(len(self.notes), 12)
        self.assertEqual(self.report["attention"], dict(new=9, open=2, clear=1))
        self.assertEqual(
            self.report["events"], dict(access=1, change=5, lost=1, restored=1, withheld=1, none=3)
        )
        causes = {key: row["cause"] for key, row in self.notes.items()}
        self.assertEqual(
            causes["build"],
            dict(kind="change", revision=3, fields=dict(status=["supported", "refuted"])),
        )
        self.assertEqual(
            causes["endpoint"],
            dict(kind="change", revision=2, fields=dict(receipt_current=[True, False])),
        )
        self.assertEqual(causes["interrupted"], dict(kind="lost", revision=4))
        self.assertEqual(causes["recovery"], dict(kind="restored", revision=5))
        self.assertEqual(
            causes["combined"],
            dict(
                kind="change",
                revision=6,
                fields=dict(status=["supported", "refuted"], receipt_current=[True, False]),
            ),
        )
        self.assertEqual(causes["held"], dict(kind="withheld"))
        self.assertEqual(causes["withdrawn"], dict(kind="access"))
        for key in ["pending", "unchanged", "repeat"]:
            self.assertIsNone(causes[key])
            self.assertEqual(
                self.notes[key]["attention"], "clear" if key == "unchanged" else "open"
            )

    def test_reconstruct_each_frame_and_cli_queue_size(self):
        for rid, row in enumerate(self.rows, 1):
            data = row["result"]
            self.assertEqual(set(data), {"id", "attention", "cause"})
            self.assertEqual(row["payload"], _length(data) - 1)
            params = dict(name="get_review_cause", arguments=dict(id=data["id"]))
            request = dict(jsonrpc="2.0", id=rid, method="tools/call", params=params)
            result = dict(
                isError=False,
                structuredContent=data,
                content=[dict(type="text", text=canonical(data))],
            )
            response = dict(jsonrpc="2.0", id=rid, result=result)
            self.assertEqual(row["request"], _length(request))
            self.assertEqual(row["response"], _length(response))
        for key, total in [("payload", 1029), ("request", 1363), ("response", 3597)]:
            self.assertEqual(self.report[key + "_bytes"], total)
            self.assertEqual(sum(row[key] for row in self.rows), total)
        # Add one separator per adjacent pair, two brackets and a final LF.
        self.assertEqual(sum(row["packet"] for row in self.rows) + len(self.rows) + 2, 2239)
        self.assertEqual(self.report["cli_bytes"], 2239)

    def test_denials_and_deterministic_output(self):
        self.assertEqual(
            set(self.report["rejected"]),
            {
                "unknown",
                "other_reviewer",
                "damaged_neighbor",
                "missing_feed",
                "withdrawn_neighbor",
                "confirmed_neighbor",
                "publication",
            },
        )
        self.assertEqual({v["response"] for v in self.report["rejected"].values()}, {144, 145})
        self.assertEqual(self.wire, (canonical(self.report) + "\n").encode())
        self.assertEqual(
            sha256(self.wire).hexdigest(),
            "4b428e2166667506a9d2f782b19dcc430c33132918cff3d3df57bf0e9421e238",
        )

    def test_check_both_copies_and_outer_fields(self):
        expected = self.notes["endpoint"]
        frame = dict(jsonrpc="2.0", id=1)
        structured = dict(isError=False, structuredContent=expected)
        content = [dict(type="text", text=canonical(expected))]
        result = dict(**structured, content=content)
        study._check(dict(**frame, result=result), 1, expected)
        for damaged in [
            dict(**frame, result=result, unrelated="other"),
            dict(**frame, result=result | dict(ticket="private")),
            dict(**frame, result=result | dict(structuredContent=expected | dict(grant="both"))),
            dict(**frame, result=result | dict(content=content * 2)),
            dict(
                **frame,
                result=dict(
                    **structured,
                    content=[dict(type="text", text=canonical(expected).replace("true", "1"))],
                ),
            ),
        ]:
            with self.subTest(frame=damaged), self.assertRaises(ValueError):
                study._check(damaged, 1, expected)
        leaked = dict(isError=True, content=[dict(type="text", text="private")])
        with self.assertRaises(ValueError):
            study._check(dict(**frame, result=leaked), 1, None)

    def test_sender_cannot_redefine_job_reference(self):
        with patch.object(study.ReviewDesk, "explain_pending_reviews", return_value=[]):
            with self.assertRaisesRegex(ValueError, "sender disagrees with job records"):
                study.benchmark()
