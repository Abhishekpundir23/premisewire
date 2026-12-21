"""Audit the example's measured payloads against the original release history."""

import gzip
import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import journal_partial_demo as demo
from premisewire import Journal, Watch, WireError, canonical, cursor, pack, parse


class PartialDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with redirect_stdout(StringIO()) as out:
            demo.main(["--json"])
        cls.data = json.loads(out.getvalue())
        if out.getvalue() != canonical(cls.data) + "\n":
            raise AssertionError("expected canonical replay")

    def test_byte_cost_includes_inventory_and_fresh_inline_fallback(self):
        self.assertEqual(set(self.data), {"logs", "notes"})
        for size, sample in self.data.items():
            policy, events = parse(sample["source"])
            opening = Journal(policy, "review").apply(
                bytes.fromhex(sample["opening"]), target=sample["since"]
            )
            self.assertEqual(opening.events, events[:2])
            frame = bytes.fromhex(sample["inline"])
            full = opening.apply(frame, target=sample["target"])
            self.assertEqual(full.events, events)
            self.assertEqual(set(sample["cases"]), {"build", "both", "fork"})
            for key, row in sample["cases"].items():
                with self.subTest(size=size, local=key):
                    cache = Journal(policy, "mirror").apply(
                        bytes.fromhex(row["local"]), target=row["pin"]
                    )
                    tips = cursor(policy, cache.events)
                    advanced = {w: tip for w, tip in tips.items() if tip[0] > 1}
                    self.assertEqual(row["inventory"], canonical(advanced))
                    self.assertEqual(row["rejected"], key == "fork")
                    if key == "fork":
                        with self.assertRaises(WireError):
                            pack(policy, events, tips)
                        self.assertEqual(bytes.fromhex(row["frame"]), frame)
                    else:
                        self.assertEqual(
                            bytes.fromhex(row["frame"]), full.update(opening.pin, cached=True)
                        )
                    suffix = pack(policy, events, tips) if key == "build" else b""
                    self.assertEqual(bytes.fromhex(row["suffix"]), suffix)
                    reply = len(bytes.fromhex(row["frame"])) + len(suffix)
                    self.assertEqual(row["reply"], reply)
                    self.assertEqual(row["bytes"], len(row["inventory"].encode()) + reply)
                    self.assertEqual(row["bytes"] < len(frame), key != "fork" and size == "logs")
                    self.assertEqual(row["extra_saves"], 0)

    def test_gzip_charges_each_component_independently(self):
        def size(raw):
            return min(len(raw), len(gzip.compress(raw, compresslevel=6, mtime=0)))

        for sample in self.data.values():
            self.assertEqual(sample["compressed_inline"], size(bytes.fromhex(sample["inline"])))
            for row in sample["cases"].values():
                self.assertEqual(row["compressed"]["inventory"], size(row["inventory"].encode()))
                self.assertEqual(
                    row["compressed"]["reply"],
                    size(bytes.fromhex(row["frame"])) + size(bytes.fromhex(row["suffix"])),
                )

    def test_same_final_answer_preserves_intervening_conflict(self):
        for sample in self.data.values():
            policy, _ = parse(sample["source"])
            opening = Journal(policy, "review").apply(
                bytes.fromhex(sample["opening"]), target=sample["since"]
            )
            _, report = Watch(opening, ["ship"]).advance(
                bytes.fromhex(sample["inline"]), target=sample["target"]
            )
            self.assertEqual(sample["report"], report)
            answer = report["answers"]["ship"]
            self.assertEqual((answer["before"], answer["after"]), ("supported", "supported"))
            self.assertEqual(answer["findings"]["returned"], "yes")
            self.assertEqual(answer["findings"]["conflict"], "yes")
            self.assertEqual(
                [s["changes"]["ship"]["status"] for s in report["steps"]],
                ["conflict", "supported", "supported"],
            )

    def test_offline_replay_contains_inert_data_and_fixed_code(self):
        with redirect_stdout(StringIO()) as out:
            demo.main([])
        html = out.getvalue()
        prefix = '<script type="application/json" id="data">'
        self.assertEqual(json.loads(html.split(prefix)[1].split("</script>")[0]), self.data)
        self.assertIn("default-src 'none'", html)
        self.assertNotRegex(html, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("style", "script"):
            body = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            checksum = b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", html)
        sample = "</script><script>throw 1</script>"
        with patch.object(demo, "run", return_value={"source": sample}):
            self.assertNotIn(sample, demo.render())
