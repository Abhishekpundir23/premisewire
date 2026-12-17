"""Recompute every outcome in the offline release queue, including retries."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import cause_queue_demo as demo
from premisewire import WireError, canonical
from premisewire.review_cause import verify_review_cause, verify_review_causes

_HOST = dict(
    case_id="queue",
    expected="3ce25849a6954f8f137f8cf44ec3dd9091f9e84085c074e9f8a5fcf0f1e8a81c",
)


class CauseQueueDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo.records()
        cls.feed, cls.reviews = demo.fixtures()
        cls.packets = json.loads(cls.data["original"]["wire"])

    def test_cli_exports_and_original_display(self):
        def export(key):
            raw = subprocess.check_output(
                [sys.executable, "-m", "examples.cause_queue_demo", "--emit", key], timeout=20
            )
            self.assertEqual(raw, (canonical(json.loads(raw)) + "\n").encode())
            return json.loads(raw)

        feed, reviews, packets = map(export, ("feed", "reviews", "packets"))
        self.assertEqual((feed, reviews, packets), (self.feed, self.reviews, self.packets))
        self.assertEqual(
            [s["status"] for s in feed["samples"]],
            ["supported", "refuted", "refuted", "supported", "supported"],
        )
        self.assertEqual(len({p["context"] for p in packets}), 4)
        recovered = dict(kind="change", revision=4, fields={"status": ["refuted", "supported"]})
        expired = dict(kind="change", revision=2, fields={"receipt_current": [True, False]})
        self.assertEqual([p["cause"] for p in packets], [recovered, expired, recovered, None])
        self.assertEqual([p["attention"] for p in packets], ["new", "new", "new", "open"])
        self.assertEqual(self.data["original"], dict(wire=canonical(packets), count=4))
        for packet, review in zip(packets, reviews, strict=True):
            actual = verify_review_cause(canonical(packet), feed, **_HOST, **review)
            self.assertEqual(packet, actual)

    def test_all_rejections_and_current_host_repairs(self):
        expected = [
            ("mira", "status", 2),
            ("dev", "receipt", 1),
            ("jo", "status", 2),
            ("mira", "receipt", 3),
        ]
        rows = self.data["rows"]
        self.assertEqual([(r["reviewer"], r["select"], r["revision"]) for r in rows], expected)
        for i, row in enumerate(rows):
            self.assertEqual(set(row["trials"]), {"missing", "duplicate", "reassign", "revoke"})
            for fault, trial in row["trials"].items():
                with self.subTest(row=i, fault=fault):
                    bad, repair = trial["attempt"], trial["repair"]
                    current = self.reviews.copy()
                    note = current[i]["note"]
                    sent = self.packets.copy()
                    if fault == "missing":
                        sent.pop(i)
                    elif fault == "duplicate":
                        sent[i] = sent[(i + 2) % 4]
                    elif fault == "revoke":
                        current[i] = dict(current[i], note=dict(note, grant="none", version=2))
                    else:
                        current[i] = dict(reviewer="kai", note=dict(note, seen=None))
                    self.assertEqual(bad, dict(count=0, wire=canonical(sent)))
                    with self.assertRaises(WireError):
                        verify_review_causes(bad["wire"], self.feed, reviews=current, **_HOST)
                    observed = verify_review_causes(
                        repair["wire"], self.feed, reviews=current, **_HOST
                    )
                    self.assertEqual(repair, dict(count=4, wire=canonical(observed)))
                    if fault == "revoke":
                        self.assertEqual(observed[i]["cause"], dict(kind="access"))
                    if fault == "reassign":
                        self.assertEqual(observed[i]["cause"]["revision"], 2)
                    changed = [j for j, p in enumerate(observed) if p != self.packets[j]]
                    self.assertEqual(changed, [i] if fault in ("revoke", "reassign") else [])

    def test_generation_does_not_mask_unexpected_results(self):
        def wrong_packet(wire, *_, **__):
            return json.loads(wire)

        def unrelated_error(wire, *args, **kwargs):
            if len(json.loads(wire)) < 4:
                raise WireError("unrelated")
            return verify_review_causes(wire, *args, **kwargs)

        for handler, failure, message in (
            (wrong_packet, ValueError, "unexpected queue accepted"),
            (unrelated_error, WireError, "unrelated"),
        ):
            with (
                patch.object(demo, "verify_review_causes", side_effect=handler),
                self.assertRaisesRegex(failure, message),
            ):
                demo.records()

    def test_standalone_page_contains_verified_records_without_raw_host_data(self):
        page = subprocess.check_output(
            [sys.executable, "-m", "examples.cause_queue_demo"], timeout=20
        ).decode()
        self.assertEqual(page, demo.render())
        data = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(data, canonical(self.data))
        self.assertNotRegex(data, r"fingerprint|baseline|checkpoint|tickets?|databaseId")
        self.assertNotRegex(page, r"https?://|innerHTML")
        self.assertIn("default-src 'none'", page)
        self.assertIn("Deliver each verified result to its intended reviewer only.", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        marker = "</script><script>__SCRIPT_HASH__"
        with patch.object(demo, "records", return_value={"label": marker}):
            self.assertNotIn(marker, demo.render())
