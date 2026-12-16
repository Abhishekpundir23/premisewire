"""Check the source order, recovery transcript and accounting of the feed experiment."""

import base64
import gzip
import json
import subprocess
import sys
import unittest
from hashlib import sha256
from itertools import accumulate, permutations

from experiments.feed_delta.explorer import render
from premisewire import canonical
from premisewire.pilot_demo import demo_plan


class FeedDeltaStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = subprocess.check_output(
            [sys.executable, "-m", "experiments.feed_delta", "--details"], timeout=90
        )
        data = json.loads(raw)
        if raw != (canonical(data) + "\n").encode():
            raise ValueError("expected canonical study output")
        cls.groups = data["groups"]
        cls.rows = data["details"]

    def test_replay_orders_include_bootstrap_duplicates_and_hidden_source(self):
        earlier = {
            "progress": "123",
            "receipt": "123",
            "rerun": "123",
            "outage": "123",
            "repeat": "223",
            "gap": "13",
            "hidden": "12",
        }
        names = set()
        for fixture, digits in earlier.items():
            for seq in set(permutations(digits)):
                name = fixture + "-" + "".join(seq)
                names.add(name)
                row = self.rows[name]
                order = [1, *map(int, seq)]
                held = list(accumulate(order, max))
                self.assertEqual(row["order"], order)
                self.assertEqual(row["expected"], held)
                self.assertEqual(row["source"], 3)
                for steps in row["methods"].values():
                    self.assertEqual([s["head"] for s in steps], held)
                    self.assertEqual([s["target"] for s in steps], order)
                for step in row["methods"]["delta"]:
                    sent = step["messages"][0]
                    if step["target"] == 1:
                        self.assertEqual(sent["kind"], "full")
                    else:
                        self.assertEqual((sent["kind"], sent["offset"]), ("delta", 1))
        self.assertEqual(len(names), 31)
        self.assertEqual(names, {k for k, v in self.rows.items() if v["group"] == "replay"})
        for totals in self.groups["replay"].values():
            self.assertEqual(totals["deliveries"], 120)
            self.assertEqual(totals["incorrect_publications"], 0)
            self.assertEqual(totals["missed_source"], 2)

    def test_every_direction_and_retry_is_charged(self):
        self.assertEqual(set(self.groups), {"replay", "stale", "loss", "fork", "extension", "long"})
        for group, totals in self.groups.items():
            rows = [v for v in self.rows.values() if v["group"] == group]
            self.assertEqual(set(totals), {"full", "ranked", "delta"})
            for method, summary in totals.items():
                self.assertTrue(all(type(n) is int for n in summary.values()))
                steps = [s for row in rows for s in row["methods"][method]]
                self.assertEqual(summary["schedules"], len(rows))
                self.assertEqual(summary["deliveries"], len(steps))
                messages = [m for step in steps for m in step["messages"]]
                payloads = [m for m in messages if m["kind"] in ("full", "ranked", "delta")]
                replies = [m for m in messages if m["kind"] in ("ack", "request", "conflict")]
                self.assertEqual(len(messages), len(payloads) + len(replies))
                self.assertEqual(len(payloads), len(replies))
                self.assertEqual(summary["packets"], len(payloads))
                extra = int(group == "loss" and method == "delta")
                self.assertEqual(summary["extra_requests"], extra)
                self.assertEqual(len(steps) + extra, len(payloads))
                for key in ("bytes", "gzip"):
                    self.assertEqual(summary["payload_" + key], sum(m[key] for m in payloads))
                    self.assertEqual(summary["reply_" + key], sum(m[key] for m in replies))
                    self.assertEqual(summary[key], sum(m[key] for m in messages))

    def test_stale_acknowledgement_overlaps_without_recovery(self):
        steps = self.rows["stale"]["methods"]["delta"]
        self.assertEqual([s["head"] for s in steps], [1, 2, 3])
        self.assertEqual([s["messages"][0]["offset"] for s in steps[1:]], [1, 1])
        self.assertEqual([s["outcome"] for s in steps], ["advanced"] * 3)
        self.assertEqual([len(s["messages"]) for s in steps], [2] * 3)

    def test_receiver_loss_prices_both_the_failed_packet_and_the_full_retry(self):
        actual = self.rows["loss"]["methods"]["delta"][-1]
        self.assertEqual((actual["head"], actual["outcome"]), (3, "advanced"))
        cases = {x["id"]: x for x in demo_plan()["cases"]}
        first, second = (cases["run-08-1"][name] for name in ("before", "after"))
        last = cases["run-08-2"]["after"]
        samples = [first, second, last]
        kind = "premisewire/run-feed/1"

        def digest(n):
            key = [kind, "parcel", [x["fingerprint"] for x in samples[:n]]]
            return sha256(canonical(key).encode()).hexdigest()

        history = dict(format=kind, case="parcel", digest=digest(3), samples=samples)
        wire = [
            (
                "delta",
                dict(
                    format="premisewire/run-delta/1",
                    case="parcel",
                    offset=2,
                    base=digest(2),
                    digest=digest(3),
                    samples=[last],
                ),
            ),
            ("request", dict(case="parcel", full=digest(3))),
            ("full", history),
            (
                "ack",
                dict(case="parcel", revision=3, digest=digest(3), fingerprint=last["fingerprint"]),
            ),
        ]
        for message, (label, value) in zip(actual["messages"], wire, strict=True):
            raw = canonical(value).encode()
            packed = gzip.compress(raw, compresslevel=6, mtime=0)
            self.assertEqual(message["kind"], label)
            self.assertEqual((message["bytes"], message["gzip"]), (len(raw), len(packed)))

    def test_false_duplicate_and_false_advance_are_separate(self):
        for group, held in (("fork", 3), ("extension", 2)):
            for method, score in self.groups[group].items():
                step = self.rows[group]["methods"][method][-1]
                self.assertEqual(score["missed_forks"], int(method == "ranked"))
                self.assertEqual(score["rejections"], int(method != "ranked"))
                self.assertEqual(
                    score["incorrect_publications"], int(method == "ranked" and held == 2)
                )
                if method == "ranked":
                    self.assertEqual(step["head"], 3)
                    self.assertEqual(step["outcome"], "duplicate" if held == 3 else "advanced")
                else:
                    self.assertEqual((step["head"], step["outcome"]), (held, "conflict"))
                    self.assertEqual(step["messages"][-1]["kind"], "conflict")

    def test_short_and_long_transfer_sizes(self):
        expected = {"replay": (206038, 132208, 166575), "long": (2541453, 94143, 104168)}
        for key, values in expected.items():
            for method, count in zip(("full", "ranked", "delta"), values, strict=True):
                self.assertEqual(self.groups[key][method]["bytes"], count)
        steps = self.rows["long"]["methods"]["delta"]
        self.assertEqual([s["head"] for s in steps], list(range(1, 65)))
        self.assertEqual([s["messages"][0]["offset"] for s in steps[1:]], list(range(1, 64)))
        # Compressed sizes can differ across zlib builds. Require the large saving only.
        long = self.groups["long"]
        self.assertLess(long["delta"]["gzip"] * 5, long["full"]["gzip"])
        self.assertGreater(long["delta"]["gzip"], long["ranked"]["gzip"])

    def test_explorer_charts_the_exact_recorded_exchanges(self):
        page = render(dict(groups=self.groups, details=self.rows))
        charts = json.loads(page.split('id="data">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(set(charts), set(self.groups))
        for key, methods in self.groups.items():
            for method, totals in methods.items():
                points = charts[key]["series"][method]
                self.assertEqual(charts[key]["count"], totals["deliveries"])
                self.assertEqual(len(points), 64 if key == "long" else 1)
                self.assertEqual(
                    points[-1],
                    [
                        totals[name]
                        for name in ("payload_bytes", "reply_bytes", "payload_gzip", "reply_gzip")
                    ],
                )
                if key == "long":
                    for previous, current in zip(points[:-1], points[1:], strict=True):
                        self.assertTrue(all(x < y for x, y in zip(previous, current, strict=True)))
        for tag in ("style", "script"):
            body = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
            pin = base64.b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{pin}'", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("innerHTML", page)
