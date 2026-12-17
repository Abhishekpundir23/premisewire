"""Test all recorded agent handoffs, independent controls and offline page exports."""

import json
import subprocess
import sys
import unittest
from base64 import b64encode
from hashlib import sha256
from unittest.mock import patch

from examples import review_cause_demo as demo
from premisewire import WireError, canonical
from premisewire.review_cause import verify_review_cause


class ReviewCauseDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo.records()

    def test_default_exports_explain_the_pass_that_is_missing_from_the_last_two_results(self):
        def export(key):
            raw = subprocess.check_output(
                [sys.executable, "-m", "examples.review_cause_demo", "--emit", key], timeout=20
            )
            self.assertEqual(raw, (canonical(json.loads(raw)) + "\n").encode())
            return json.loads(raw)

        feed, note, packet = map(export, ("feed", "note", "packet"))
        self.assertEqual((feed, note), demo.fixtures())
        self.assertEqual(note["seen"]["revision"], 2)
        self.assertEqual([s["status"] for s in feed["samples"][-2:]], ["refuted"] * 2)
        expected = "5612a69ffd6bd438110ee2a08ee9aa1b90e031ce8163fdafc36d22b4a4332aff"
        wire = self.data[0]["deliveries"]["status"][1]["wire"]
        self.assertEqual(wire, canonical(packet))
        self.assertEqual(
            verify_review_cause(
                wire, feed, note=note, case_id="handoff", reviewer="mira", expected=expected
            ),
            packet,
        )
        self.assertEqual(
            packet["cause"],
            dict(kind="change", revision=3, fields=dict(status=["refuted", "supported"])),
        )

    def test_first_transition_for_every_graph_selection_and_display(self):
        # Indexed by the last displayed result R1 through R4.
        receipt = dict(kind="change", revision=2, fields=dict(receipt_current=[True, False]))
        fail = dict(kind="change", revision=2, fields=dict(status=["supported", "refuted"]))
        both = dict(fail, fields=receipt["fields"] | fail["fields"])
        first = dict(kind="change", revision=3, fields=dict(status=["refuted", "supported"]))
        late = dict(fail, revision=4)
        lost = dict(kind="lost", revision=3)
        recovery = dict(kind="restored", revision=4)
        reference = {
            "pass": {
                "status": [fail, first, late, None],
                "receipt": [receipt, None, None, None],
                "both": [both, first, late, None],
            },
            "split": {
                "status": [late, late, late, None],
                "receipt": [receipt, None, None, None],
                "both": [receipt, late, late, None],
            },
            "gap": {
                "status": [fail, lost, recovery, None],
                "receipt": [receipt, lost, recovery, None],
                "both": [both, lost, recovery, None],
            },
        }
        self.assertEqual([story["id"] for story in self.data], list(reference))
        contexts = set()
        for story in self.data:
            name = story["id"]
            sequence = {"pass": "PFPFF", "split": "PPPFF", "gap": "PF-FF"}[name]
            self.assertEqual(
                story["timeline"],
                [
                    None
                    if s == "-"
                    else dict(status="supported" if s == "P" else "refuted", receipt=i == 0)
                    for i, s in enumerate(sequence)
                ],
            )
            self.assertEqual(set(story["deliveries"]), set(reference[name]))
            for scope, deliveries in story["deliveries"].items():
                for row, cause in zip(deliveries, reference[name][scope], strict=True):
                    packet = json.loads(row["wire"])
                    self.assertEqual(packet["cause"], cause)
                    self.assertEqual(packet["attention"], "new" if cause else "open")
                    self.assertEqual(row["checks"], dict(same=True, later=False, revoked=False))
                    contexts.add(packet["context"])
        self.assertEqual(len(contexts), 36)

    def test_replay_stops_if_a_later_display_succeeds_or_the_checker_breaks(self):
        def accept(wire, *_args, **_kwargs):
            return json.loads(wire)

        def fail_later(wire, feed, **host):
            if host["note"]["seen"]["revision"] > 1:
                raise WireError("unrelated")
            return verify_review_cause(wire, feed, **host)

        for response, failure, message in (
            (accept, ValueError, "unexpected explanation accepted"),
            (fail_later, WireError, "unrelated"),
        ):
            with (
                patch.object(demo, "verify_review_cause", side_effect=response),
                self.assertRaisesRegex(failure, message),
            ):
                demo.records()

    def test_standalone_page_keeps_private_inputs_out_of_the_message_view(self):
        raw = subprocess.check_output(
            [sys.executable, "-m", "examples.review_cause_demo"], timeout=30
        )
        page = raw.decode()
        self.assertEqual(page, demo.render())
        data = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(data, canonical(self.data))
        self.assertNotRegex(
            page, r"fingerprint|checkpoint|baseline|tickets?|databaseId|https?://|innerHTML"
        )
        self.assertIn("default-src 'none'", page)
        for tag in ("script", "style"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        marker = "</script><script>__SCRIPT_HASH__"
        with patch.object(demo, "records", return_value={"label": marker}):
            self.assertNotIn(marker, demo.render())
