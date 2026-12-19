"""Validate the saved release records and every packet shown by the offline viewer."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import journal_demo as demo
from premisewire import Journal, WireError, digest, pack, parse, receipt, verify_visibility


def embedded(page):
    start = '<script type="application/json" id="data">'
    return json.loads(page.split(start, 1)[1].split("</script>", 1)[0])


def groups(name):
    return json.loads((demo.FIXTURES / f"{name}.json").read_bytes())


class JournalDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = embedded(cls.page)
        cls.records = cls.data["records"]
        cls.before, cls.after = (
            parse((demo.FIXTURES / name).read_text(encoding="utf-8"))
            for name in ("before.pw", "after.pw")
        )
        policy, events = cls.after
        cls.empty = Journal(policy, "release")
        cls.saved = Journal(policy, "release", cls.before[1], boundaries=groups("before"))
        cls.final = Journal(policy, "release", events, boundaries=groups("after"))

    def test_one_snapshot_three_journal_pins_and_two_verdict_sequences(self):
        policy, events = self.after
        self.assertEqual(self.before, (policy, events[:2]))
        self.assertEqual(self.data["messages"], {e.id: e.evidence for e in events[2:]})
        self.assertEqual([e.id for e in events[2:]], ["lab:1", "lab:2"])
        self.assertEqual((events[3].kind, events[3].value), ("retract", "lab:1"))
        self.assertEqual(receipt(*self.before, demo.GOAL), receipt(*self.after, demo.GOAL))
        self.assertEqual(self.data["snapshot"], digest(*self.after))
        self.assertEqual(self.data["target"], self.final.pin)
        self.assertEqual(set(self.records), {"release", "staging", "together"})
        self.assertEqual(len({r["pin"] for r in self.records.values()}), 3)
        for key, record in self.records.items():
            with self.subTest(key=key):
                merged = key == "together"
                receiver = "staging" if key == "staging" else "release"
                cuts = groups("together" if merged else "after")
                self.assertEqual(cuts[:2], groups("before"))
                self.assertEqual(record["receiver"], receiver)
                original = Journal(policy, receiver, events, boundaries=cuts)
                self.assertEqual(record["pin"], original.pin)
                report = verify_visibility(
                    self.before, self.after, demo.GOAL, record["report"], boundaries=cuts[2:]
                )
                self.assertEqual(report["after_snapshot"], self.data["snapshot"])
                self.assertEqual(report["before"], "supported")
                self.assertEqual(report["after"], "supported")
                self.assertEqual(report["findings"]["conflict"], "no" if merged else "yes")
                states = [s["status"] for s in report["steps"]]
                self.assertEqual(states, ["supported"] if merged else ["conflict", "supported"])

    def test_packet_totals_include_headers_and_count_actual_evidence(self):
        events = self.after[1]
        self.assertEqual(self.data["cache_bytes"], len(pack(*self.after)))
        self.assertEqual(self.data["cache_bytes"], 296)
        for key, record in self.records.items():
            transfers = record["transfers"]
            self.assertEqual(set(transfers), {"full", "update", "cached"})
            for mode, transfer in transfers.items():
                with self.subTest(key=key, mode=mode):
                    frame = bytes.fromhex(transfer["packet"])
                    cached = mode == "cached"
                    rows = events if mode == "full" else events[2:]
                    count = 0 if cached else len(rows)
                    payload = 0 if cached else sum(4 + len(e.evidence.encode()) for e in rows)
                    self.assertEqual(transfer["size"], len(frame))
                    self.assertEqual(len(frame), 36 + len(rows) + payload)
                    self.assertEqual(len(frame), {"full": 252, "update": 127, "cached": 38}[mode])
                    self.assertEqual(frame[:4].decode(), transfer["format"])
                    self.assertEqual(transfer["format"], "PWC1" if cached else "PWJ1")
                    self.assertEqual(frame[4:36].hex(), transfer["offered"])
                    self.assertEqual(transfer["evidence"], count)
                    for e in events:
                        self.assertEqual(e.evidence.encode() in frame, not cached and e in rows)
                    if cached:
                        # Sorted writer number 1 is the lab. Only bit 7 ends a save.
                        self.assertEqual(frame[36:], bytes([1 if key == "together" else 129, 129]))
                        self.assertGreater(
                            len(frame) + self.data["cache_bytes"], transfers["full"]["size"]
                        )

    def test_reviewer_replays_nine_packets_with_one_independent_target(self):
        for key, record in self.records.items():
            for mode, transfer in record["transfers"].items():
                with self.subTest(key=key, mode=mode):
                    reviewer = self.empty if mode == "full" else self.saved
                    cache = self.after[1] if mode == "cached" else None
                    frame = bytes.fromhex(transfer["packet"])
                    result = transfer["result"]
                    self.assertEqual(transfer["base"], reviewer.pin)
                    self.assertEqual(transfer["offered"] == reviewer.pin, key != "staging")
                    self.assertEqual(result["accepted"], key == "release")
                    if key != "release":
                        with self.assertRaises(WireError) as error:
                            reviewer.apply(frame, target=self.final.pin, cache=cache)
                        self.assertEqual(str(error.exception), result["error"])
                    else:
                        updated = reviewer.apply(frame, target=self.final.pin, cache=cache)
                        self.assertEqual(updated.pins, self.final.pins)
                        self.assertEqual(updated.pin, result["saved"])
                        retry = updated.apply(frame, target=self.final.pin, cache=cache)
                        self.assertEqual(retry.pin, result["retried"])
                        self.assertEqual(retry.boundaries, updated.boundaries)
                        if mode == "cached":
                            with self.assertRaises(WireError):
                                reviewer.apply(frame, target=self.final.pin, cache=self.before[1])

    def test_cli_matches_render_and_embeds_only_inert_synthetic_data(self):
        with redirect_stdout(StringIO()) as out:
            demo.main()
        self.assertEqual(out.getvalue(), self.page + "\n")
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("script", "style"):
            body = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            checksum = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)
        for name, options in (
            ("record", self.records),
            ("mode", self.records["release"]["transfers"]),
        ):
            for value in options:
                self.assertIn(f'name="{name}" type="radio" value="{value}"', self.page)
        malicious = "</script><script>alert(1)</script>"
        payload = dict(self.data, messages={"lab:1": malicious})
        with patch.object(demo, "_replay", return_value=payload):
            page = demo.render()
        self.assertNotIn(malicious, page)
        self.assertEqual(embedded(page), payload)
