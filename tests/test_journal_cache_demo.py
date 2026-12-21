"""Verify the front desk replay independently of the displayed verdicts."""

import json
import unittest
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from examples import journal_cache_demo as demo
from premisewire import Journal, Watch, WireError, canonical, parse, receipt


def main(*args):
    with redirect_stdout(StringIO()) as stream:
        demo.main(args)
    return stream.getvalue()


def embedded(page):
    tag = '<script type="application/json" id="data">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class JournalCacheDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = main()
        cls.data = embedded(cls.page)
        cls.policy, cls.events = parse(cls.data["source"])
        cls.cache = Journal(cls.policy, "audio").apply(
            bytes.fromhex(cls.data["cache_frame"]), target=cls.data["cache_pin"]
        )
        cls.opening = Journal(cls.policy, "front").apply(
            bytes.fromhex(cls.data["opening_frame"]), target=cls.data["opening_pin"]
        )

    def test_same_three_events_do_not_imply_the_same_hold(self):
        self.assertEqual(self.data["evidence"], {e.id: e.evidence for e in self.events})
        self.assertEqual(
            self.cache.boundaries, [dict(kind="commit", events=["sound:1", "wing:1", "wing:2"])]
        )
        self.assertEqual(self.opening.events, self.events[:1])
        self.assertEqual(self.data["receiver"], self.opening.receiver)
        self.assertEqual(self.data["cache_receiver"], self.cache.receiver)
        self.assertNotEqual(self.cache.receiver, self.opening.receiver)
        self.assertEqual(set(self.data["cases"]), {"separate", "atomic", "gap"})
        pins = set()
        for mode, row in self.data["cases"].items():
            with self.subTest(mode=mode):
                target = row["target"]
                pins.add(target)
                data = bytes.fromhex(row["cached"])
                inline = bytes.fromhex(row["inline"])
                self.assertEqual((data[:4], len(data)), (b"PWC1", 38))
                self.assertEqual((inline[:4], len(inline)), (b"PWJ1", 120))
                full = self.opening.apply(inline, target=target)
                self.assertEqual(full.snapshot, self.cache.snapshot)
                self.assertEqual(
                    self.opening.apply(data, target=target, cache=self.cache).update(),
                    full.update(),
                )
                self.assertEqual(
                    self.opening.apply(data, target=target, cache=list(self.events)).update(),
                    full.update(),
                )
                _, report = Watch.replay(full, ["start"], target=target, since=self.opening.pin)
                self.assertEqual(row["report"], report)
                self.assertEqual(report["complete"], mode != "gap")
                self.assertEqual(len(report["steps"]), 2 if mode == "separate" else 1)
                expected = {"separate": "yes", "atomic": "no", "gap": "unknown"}[mode]
                finding = full.visibility("start", since=self.opening.pin)["findings"]
                self.assertEqual(finding, report["answers"]["start"]["findings"])
                self.assertEqual((finding["conflict"], finding["returned"]), (expected, expected))
                self.assertEqual(row["receipt"], receipt(self.policy, self.opening.events, "start"))
                self.assertEqual(row["receipt"], receipt(self.policy, self.events, "start"))
        self.assertEqual(len(pins), 3)

    def test_wrong_closing_pin_or_changed_report_refused(self):
        _, other = parse(self.data["source"].replace("cutting out", "distorted"))
        changed = Journal(self.policy, "audio", other, boundaries=self.cache.boundaries)
        saved = Watch(self.opening, ["start"])
        for mode, row in self.data["cases"].items():
            data = bytes.fromhex(row["cached"])
            self.assertTrue(row["audio_pin_rejected"])
            with self.subTest(mode=mode):
                other_targets = {c["target"] for c in self.data["cases"].values()} - {row["target"]}
                for target in [self.cache.pin, *sorted(other_targets)]:
                    with self.assertRaises(WireError):
                        saved.advance(data, target=target, cache=self.cache)
                with self.assertRaises(WireError):
                    saved.advance(data, target=row["target"], cache=changed)
                self.assertEqual(saved.pin, self.data["opening_pin"])

    def test_html_uses_the_checked_data_and_only_the_fixed_script(self):
        self.assertEqual(main("--json"), canonical(self.data) + "\n")
        self.assertIn("default-src 'none'", self.page)
        self.assertNotRegex(self.page, r"https?://|innerHTML|unsafe-inline|document\.write|fetch\(")
        for tag in ("style", "script"):
            text = self.page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            checksum = b64encode(sha256(text.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)
        for name, values in [("mode", self.data["cases"]), ("pin", ("front", "audio"))]:
            for value in values:
                self.assertIn(f'name="{name}" value="{value}"', self.page)
        sample = "</script><script>alert(1)</script>"
        payload = dict(self.data, source=sample)
        with patch.object(demo, "run", return_value=payload):
            page = demo.render()
        self.assertNotIn(sample, page)
        self.assertEqual(embedded(page), payload)
