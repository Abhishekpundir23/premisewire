"""The transport comparison must preserve menu costs, routes and queue receipts."""

import shutil
import subprocess
import unittest
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from experiments.correction_frames import study
from premisewire import WireError

FROZEN = "a990202cd3759ef7c37d4f6ec74ecfd16371313004fe903b5fbed9f8e6ea77d1"


def supported():
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.check_output([node, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


class FrameStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flows = list(study.flows())

    def test_delivery_mix_and_routes(self):
        self.assertEqual(study.fingerprint(), FROZEN)
        self.assertEqual(len(self.flows), 216)
        counts = Counter()
        routes = set()
        for flow in self.flows:
            name = flow.messages[0].name
            counts[flow.path, len(name), flow.retries] += 1
            self.assertEqual(len(flow.messages), 2 if flow.path == "expanded" else 1)
            for item in flow.messages:
                self.assertEqual(item.name, name)
                self.assertNotIn((name, item.stage), routes)
                routes.add((name, item.stage))
                self.assertEqual(set(item.vector()), {"conversation", "stage", "envelope", "frame"})
        self.assertEqual(len(routes), 288)
        self.assertEqual(
            counts,
            {
                (path, size, retries): 8
                for path in ("short", "all", "expanded")
                for size in (4, 16, 48)
                for retries in (0, 1, 3)
            },
        )

    def test_send_menu_once_and_replay_each_action(self):
        flow = next(f for f in self.flows if f.path == "expanded")
        menu = len(flow.menu)
        sizes = dict(
            json=sum(len(m.envelope) for m in flow.messages),
            routed=sum(len(m.raw) for m in flow.messages),
            pws1=sum(len(m.frame) for m in flow.messages),
            body=sum(
                33 + (len(m.choice.split(":")[0]) + 2 if m.choice not in (None, "all") else 0)
                for m in flow.messages
            ),
            base64=sum(4 * ((len(m.frame) + 2) // 3) for m in flow.messages),
        )
        for retries in (0, 1, 3):
            row = study.costs(replace(flow, retries=retries))
            self.assertEqual(row["menus"], menu)
            for method, n in sizes.items():
                self.assertEqual(row["first_" + method], menu + n)
                self.assertEqual(row[method], menu + (1 + retries) * n)

    def test_channel_must_supply_the_route_for_a_bare_reply(self):
        item = self.flows[0].messages[0]
        other = self.flows[1].messages[0]
        self.assertEqual(item.raw, other.raw)
        self.assertNotEqual(item.name, other.name)
        self.assertRaises(WireError, study.receive, "routed", item, {}, other.name, item.stage)
        self.assertEqual(study.receive("routed", item, {}, item.name, item.stage), item.envelope)

    def test_peer_cannot_substitute_or_omit_results(self):
        item = self.flows[0].messages[0]
        good = dict(frame=item.frame.hex(), envelope=item.envelope.decode())
        for data in ([], [good, good], [dict(good, envelope="")], [dict(good, frame="00")]):
            with patch.object(study, "run", return_value=SimpleNamespace(stdout=study.wire(data))):
                with self.assertRaises(ValueError):
                    study.compare([item], [item.vector()])

    @unittest.skipUnless(supported(), "Node.js 22+ required for frame comparison")
    def test_frozen_frame_replay(self):
        report = study.study()
        self.assertEqual(report["study"], FROZEN)
        self.assertTrue(report["meets_screen"])
        self.assertNotIn("local", report)
        self.assertEqual(
            report["totals"],
            dict(
                conversations=216,
                actions=288,
                deliveries=672,
                menus=49965,
                json=220765,
                pws1=95136,
                routed=144213,
                base64=111341,
                body=75872,
                first_json=123165,
                first_pws1=69324,
                first_routed=90357,
                first_base64=76269,
                first_body=61068,
            ),
        )
        self.assertEqual(
            report["per_transport"],
            dict(
                recorded=216,
                expanded=72,
                duplicate=384,
                stale=1728,
                substitutions=288,
                wrong_stage=288,
                wrong_destination=288,
            ),
        )
        self.assertEqual(report["retained_bytes"], dict(menu=49965, more=9792, display=19677))
        for key in ("by_path", "by_width"):
            self.assertEqual(sum(report[key].values(), Counter()), report["totals"])
