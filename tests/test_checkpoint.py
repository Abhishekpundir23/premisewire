"""A guarded notice must satisfy an independently selected writer checkpoint."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    ReplyInbox,
    WireError,
    canonical,
    capture_network,
    issue_checkpoint,
    issue_reply,
)
from premisewire.checkpoint import MAX_CHECKPOINT, SCOPES

_DIR = Path(__file__).resolve().parents[1] / "examples" / "network"
_A, _B, _C = (_DIR / f"{name}.pwn" for name in ("before", "after", "latest"))
_BEFORE, _REVIEWED, _LATEST = (p.read_text(encoding="utf-8") for p in (_A, _B, _C))
_ID = "case-29"
_GRAPH = """network 1 desk
node build pass
wire 1 build.42
source ci primary note
source backup override
source editor memo
rule main pass <- primary
rule secondary pass <- rescue
rule rescue rescue <- !override
ci:1 + primary "Checked on device"
node qa ready
use build as built
wire 1 qa.42
rule trust ready <- built
node docs published
wire 1 docs.42
source writer published
writer:1 + published "Release guide"
"""
# The two currently inactive rules create a possible path through backup.
_ALT = _GRAPH.replace("node qa ", 'backup:1 + !override "Independent check"\nnode qa ')
_MEMO = _GRAPH.replace("node qa ", 'editor:1 + memo "A note"\nnode qa ')
_NOTE = _GRAPH.replace("node qa ", 'ci:2 + note "A note"\nnode qa ')


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.serial = 0

    def setup_pair(
        self,
        scope="dependencies",
        *,
        node="qa",
        before=_BEFORE,
        reviewed=_REVIEWED,
        unavailable=(),
        ordered=False,
    ):
        self.serial += 1
        sender = ReplyInbox(self.root / f"s{self.serial}")
        desk = ReplyInbox(self.root / f"d{self.serial}")
        pair = dict(
            before=before, reviewed=reviewed, node=node, request=_ID, unavailable=unavailable
        )
        for db in (sender, desk):
            db.publish(reviewed, expected_revision=0, unavailable=unavailable)
        sender.register(**pair, notify="desk")
        desk.register(**pair, receive="desk", guard=scope, ordered=ordered)
        sender.deliver(issue_reply(**pair), request=_ID)
        return desk, canonical(sender.prepare_notice(_ID)["notice"]).encode()

    def test_epoch_range_policy_and_rejected_attempts_leave_no_floor(self):
        desk, wire = self.setup_pair(ordered=True)
        self.assertIs(desk.status(_ID)["ordered"], True)
        packet = issue_checkpoint(_REVIEWED, "qa", epoch=2**53 - 1)
        for invalid in (True, False, 1.0, 0, -1, "2", 2**53):
            with self.assertRaises(WireError):
                issue_checkpoint(_REVIEWED, "qa", epoch=invalid)
            with self.assertRaises(WireError):
                desk.receive_notice(wire, request=_ID, checkpoint={**packet, "epoch": invalid})
        for invalid in ({"ordered": True}, {"guard": "inputs", "ordered": 1}):
            with self.assertRaises(WireError):
                desk.register(_BEFORE, _REVIEWED, "qa", request="bad", receive="desk", **invalid)
        for invalid in (
            {"notice": wire, "checkpoint": {**packet, "extra": 1}},
            {"notice": wire, "checkpoint": packet, "expected_revision": 0},
            {"notice": b"{}", "checkpoint": packet},
        ):
            with self.assertRaises(WireError):
                desk.receive_notice(request=_ID, **invalid)
        ordinary, plain = self.setup_pair()
        with self.assertRaises(WireError):
            ordinary.receive_notice(plain, request=_ID, checkpoint=packet)
        first = desk.receive_notice(
            wire, request=_ID, checkpoint=issue_checkpoint(_REVIEWED, "qa", epoch=1)
        )
        self.assertEqual(first["outcome"], "recorded")
        self.assertEqual(first["completion"]["epoch"], 1)
        duplicate = desk.receive_notice(wire, request=_ID, checkpoint=packet)
        self.assertEqual(duplicate["outcome"], "duplicate")
        self.assertEqual(duplicate["gate"]["minimum_epoch"], 2**53 - 1)
        self.assertEqual(duplicate["completion"], first["completion"])
        self.assertEqual(duplicate["ack"], first["ack"])

    def test_replacement_inherits_highest_observation_and_its_binding(self):
        desk, wire = self.setup_pair(ordered=True)
        pin = issue_checkpoint(_REVIEWED, "qa", epoch=7, unavailable=["qa"])
        self.assertEqual(desk.receive_notice(wire, request=_ID, checkpoint=pin)["outcome"], "held")
        pair = dict(before=_BEFORE, reviewed=_REVIEWED, node="qa", request="retry")
        with self.assertRaises(WireError):
            desk.register(**pair, receive="desk", guard="dependencies", replaces=_ID)
        self.assertEqual(desk.status(_ID)["state"], "pending")
        desk.register(**pair, receive="desk", guard="dependencies", ordered=True, replaces=_ID)
        sender = ReplyInbox(self.root / "s1")
        sender.register(**pair, notify="desk")
        sender.deliver(issue_reply(**pair), request="retry")
        notice = sender.prepare_notice("retry")["notice"]

        def attempt(epoch):
            return ReplyInbox(desk.path).receive_notice(
                notice, request="retry", checkpoint=issue_checkpoint(_REVIEWED, "qa", epoch=epoch)
            )

        self.assertEqual(attempt(6)["gate"]["state"], "older")
        with self.assertRaises(WireError):
            attempt(7)
        self.assertEqual(attempt(8)["completion"]["epoch"], 8)
        self.assertEqual(desk.status(_ID)["state"], "superseded")

    def test_delayed_check_of_a_superseded_request_protects_its_successors(self):
        desk, wire = self.setup_pair(ordered=True)
        for key, previous in (("second", _ID), ("third", "second")):
            pair = dict(before=_BEFORE, reviewed=_REVIEWED, node="qa", request=key)
            desk.register(
                **pair, receive="desk", guard="dependencies", ordered=True, replaces=previous
            )
        self.assertEqual(
            desk.register(
                **pair, receive="desk", guard="dependencies", ordered=True, replaces=previous
            ),
            desk.status("third"),
        )
        sender = ReplyInbox(self.root / "s1")
        sender.register(**pair, notify="desk")
        sender.deliver(issue_reply(**pair), request="third")
        notice = sender.prepare_notice("third")["notice"]
        newer = issue_checkpoint(_LATEST, "qa", epoch=2)
        retired = desk.receive_notice(wire, request=_ID, checkpoint=newer)
        self.assertEqual(retired["outcome"], "superseded")
        self.assertEqual(retired["gate"]["minimum_epoch"], 2)
        older = issue_checkpoint(_REVIEWED, "qa", epoch=1)
        result = desk.receive_notice(notice, request="third", checkpoint=older)
        self.assertEqual(result["gate"]["state"], "older")
        self.assertIsNone(result["ack"])
        self.assertEqual(desk.status("third")["state"], "pending")

    def test_ordering_cannot_detect_an_epoch_neither_side_has_seen(self):
        desk, wire = self.setup_pair(ordered=True)
        seen = issue_checkpoint(_REVIEWED, "qa", epoch=1)
        newer = issue_checkpoint(_LATEST, "qa", epoch=2)
        first = desk.receive_notice(wire, request=_ID, checkpoint=seen)
        self.assertEqual(first["outcome"], "recorded")
        desk.publish(_LATEST, expected_revision=1)
        late = desk.receive_notice(wire, request=_ID, checkpoint=newer)
        self.assertEqual(late["outcome"], "duplicate")
        self.assertFalse(late["delivery"]["current"])
        self.assertEqual(first["completion"], late["completion"])

    def test_dependency_scope_is_exact_and_no_raw_history_travels(self):
        data = issue_checkpoint(_REVIEWED, "qa")
        self.assertEqual(data["scope"], "dependencies")
        self.assertEqual(data["format"], "premisewire/checkpoint/1")
        self.assertEqual(data["node"], "qa")
        self.assertEqual(
            data["writers"],
            {
                "build": {
                    "ci": [3, "94ac9d37dc6cba9434c63bcac2b955d09574b3fd78698c4c437d0007e9bb5792"]
                },
                "qa": {
                    "lab": [1, "e3ab2d3945b9bc82996d868a9b51337224977a95b33534c556689d9745d01e19"]
                },
            },
        )
        self.assertNotIn("Run 29", canonical(data))
        self.assertEqual(data, issue_checkpoint(_REVIEWED, "qa", unavailable=["docs"]))
        snapshot = issue_checkpoint(_REVIEWED, "qa", scope="snapshot")
        self.assertEqual(snapshot["snapshot"], capture_network(_REVIEWED)["fingerprint"])
        self.assertEqual(set(snapshot), {"format", "scope", "node", "snapshot"})
        diamond = issue_checkpoint(_REVIEWED, "coordinator")
        self.assertEqual(set(diamond["writers"]), {"build", "release", "qa", "coordinator"})
        self.assertEqual(diamond["writers"]["coordinator"], {})

    def test_inputs_covers_inactive_and_negated_paths_including_empty_writers(self):
        pin = issue_checkpoint(_GRAPH, "qa", scope="inputs")
        self.assertEqual(set(pin["writers"]["build"]), {"ci", "backup"})
        self.assertEqual(pin["writers"]["qa"], {})
        self.assertIsNone(pin["writers"]["build"]["backup"])
        self.assertEqual(pin, issue_checkpoint(_MEMO, "qa", scope="inputs"))
        for authority in (_MEMO, _NOTE, _ALT):
            for scope in ("inputs", "dependencies"):
                desk, wire = self.setup_pair(scope, before=_GRAPH, reviewed=_GRAPH)
                result = desk.receive_notice(
                    wire, request=_ID, checkpoint=issue_checkpoint(authority, "qa", scope=scope)
                )
                skip = authority == _MEMO and scope == "inputs"
                self.assertEqual(result["outcome"], "recorded" if skip else "held")
                self.assertEqual(result["gate"]["behind"], [] if skip else ["build"])
                if skip:
                    continue
                desk.publish(authority, expected_revision=1)
                retry = desk.receive_notice(
                    wire, request=_ID, checkpoint=issue_checkpoint(authority, "qa", scope=scope)
                )
                self.assertEqual(retry["outcome"], "stale" if authority == _ALT else "recorded")

    def test_gate_cannot_be_removed_or_substituted_on_retry_or_replacement(self):
        pair = dict(before=_BEFORE, reviewed=_REVIEWED, node="qa", request=_ID)
        desk, wire = self.setup_pair()
        self.assertEqual(desk.status(_ID)["guard"], "dependencies")
        for other in (None, "snapshot", "network", "inputs"):
            with self.assertRaises(WireError):
                desk.register(**pair, receive="desk", guard=other)
            with self.assertRaises(WireError):
                desk.register(
                    **(pair | dict(request="new")), receive="desk", guard=other, replaces=_ID
                )
            with self.assertRaises(WireError):
                desk.receive_notice(
                    wire,
                    request=_ID,
                    checkpoint=issue_checkpoint(_REVIEWED, "qa", scope=other) if other else None,
                )
        for invalid in (
            {"guard": "inputs"},
            {"notify": "desk", "guard": "inputs"},
            {"receive": "desk", "guard": "other"},
            {"receive": "desk", "guard": True},
        ):
            with self.assertRaises(WireError):
                desk.register(**(pair | dict(request="new")), **invalid)
        self.assertEqual(desk.status(_ID)["state"], "pending")
        desk.register(
            **(pair | dict(request="new")), receive="desk", guard="dependencies", replaces=_ID
        )
        retired = desk.receive_notice(wire, request=_ID, checkpoint=issue_checkpoint(_LATEST, "qa"))
        self.assertEqual(retired["outcome"], "superseded")
        self.assertEqual(retired["retirement"], desk.notice_retirement(_ID))
        self.assertIsNone(retired["ack"])

    def test_unguarded_route_does_not_ignore_a_supplied_checkpoint(self):
        desk, wire = self.setup_pair(None)
        with self.assertRaises(WireError):
            desk.receive_notice(wire, request=_ID, checkpoint=issue_checkpoint(_LATEST, "qa"))
        self.assertEqual(desk.status(_ID)["state"], "pending")
        self.assertEqual(desk.receive_notice(wire, request=_ID)["outcome"], "recorded")

    def test_late_correction_is_held_then_freshness_decided_at_catchup(self):
        for scope in SCOPES:
            desk, wire = self.setup_pair(scope)
            pin = issue_checkpoint(_LATEST, "qa", scope=scope)
            result = desk.receive_notice(wire, request=_ID, checkpoint=pin)
            self.assertEqual(result["outcome"], "held")
            self.assertTrue(result["delivery"]["current"])
            self.assertEqual(
                result["gate"]["state"], "mismatch" if scope == "snapshot" else "behind"
            )
            self.assertIsNone(result["completion"])
            self.assertIsNone(result["ack"])
            desk.publish(_LATEST, expected_revision=1)
            result = desk.receive_notice(wire, request=_ID, checkpoint=pin)
            self.assertEqual(result["gate"]["state"], "ready")
            self.assertEqual(result["outcome"], "stale")
            self.assertTrue(result["delivery"]["same_action"])
            self.assertIsNone(desk.notice_ack(_ID))

    def test_advance_unrelated_to_target_can_pass_only_scoped_guards(self):
        for scope in SCOPES:
            desk, wire = self.setup_pair(scope, node="support")
            packet = issue_checkpoint(_LATEST, "support", scope=scope)
            data = canonical(packet).encode()
            result = desk.receive_notice(wire, request=_ID, checkpoint=data + b"\n")
            if scope in ("network", "snapshot"):
                self.assertEqual(result["outcome"], "held")
                desk.publish(_LATEST, expected_revision=1)
                result = desk.receive_notice(wire, request=_ID, checkpoint=packet)
            self.assertEqual(result["outcome"], "recorded")
            self.assertEqual(result["completion"]["checkpoint"], hashlib.sha256(data).hexdigest())
            self.assertEqual(result["gate"]["checkpoint"], result["completion"]["checkpoint"])
            retry = desk.receive_notice(wire, request=_ID, checkpoint=canonical(packet))
            self.assertEqual(retry["outcome"], "duplicate")
            self.assertEqual(retry["completion"], result["completion"])

    def test_see_all_conflicting_and_missing_sources(self):
        desk, wire = self.setup_pair("network")
        desk.publish(_REVIEWED, expected_revision=1, unavailable=["qa"])
        other = _LATEST.replace("Typo in a draft", "Different typo in a draft")
        pin = issue_checkpoint(other, "qa", scope="network", unavailable=["build", "support"])
        result = desk.receive_notice(wire, request=_ID, checkpoint=pin)
        self.assertEqual(result["outcome"], "held")
        self.assertEqual(result["gate"]["state"], "fork")
        self.assertEqual(result["gate"]["behind"], ["build"])
        self.assertEqual(result["gate"]["fork"], ["docs"])
        self.assertEqual(result["gate"]["unavailable"], ["build", "qa", "support"])
        self.assertIsNone(result["ack"])

    def test_unavailable_then_restored_with_identical_tips(self):
        for scope in SCOPES:
            desk, wire = self.setup_pair(scope)
            pin = issue_checkpoint(_REVIEWED, "qa", scope=scope, unavailable=["build"])
            held = desk.receive_notice(wire, request=_ID, checkpoint=pin)
            self.assertEqual(held["outcome"], "held")
            with self.assertRaises(WireError):
                desk.receive_notice(wire, request=_ID, checkpoint=pin, expected_revision=0)
            result = desk.receive_notice(
                wire, request=_ID, checkpoint=issue_checkpoint(_REVIEWED, "qa", scope=scope)
            )
            self.assertEqual(result["outcome"], "recorded")

    def test_canonical_packets_and_exact_dependency_set_required(self):
        desk, wire = self.setup_pair()
        data = issue_checkpoint(_REVIEWED, "qa")
        writers = data["writers"]
        text = canonical(data)
        invalid = [
            False,
            {},
            [],
            b" " * (MAX_CHECKPOINT + 1),
            b"\xff",
            " " + text,
            text + "\r\n",
            text + "\n\n",
            json.dumps(data),
            '{"scope":"dependencies",' + text[1:],
            data | {"extra": 1},
            data | {"format": "2"},
            data | {"node": "build"},
            data | {"policy": "0" * 64},
            data | {"writers": {"qa": writers["qa"]}},
            data | {"writers": writers | {"build": {}}},
            data | {"writers": writers | {"docs": {}}},
            issue_checkpoint(_REVIEWED.replace("parcel.42", "other.42"), "qa"),
        ]
        for missing in ("qa", None, ["not_here"], ["qa", "qa"], ["qa", "build"], [True], [[]]):
            invalid.append(data | {"unavailable": missing})
        for tip in (
            [False, "a" * 64],
            [0, "a" * 64],
            [1.0, "a" * 64],
            [1, "X" * 64],
            ["1", "a" * 64],
            [2049, "a" * 64],
            {},
            [1],
            [],
        ):
            invalid.append(data | {"writers": writers | {"build": {"ci": tip}}})
        for bad in invalid:
            with self.assertRaises(WireError):
                desk.receive_notice(wire, request=_ID, checkpoint=bad)
        self.assertEqual(desk.status(_ID)["state"], "pending")
        self.assertIsNone(desk.notice_ack(_ID))
        self.assertEqual(
            desk.receive_notice(wire, request=_ID, checkpoint=text)["outcome"], "recorded"
        )

    def test_authority_input_and_snapshot_validation(self):
        for scope in ("other", None, False, []):
            with self.assertRaises(WireError):
                issue_checkpoint(_GRAPH, "qa", scope=scope)
        for name in ("unknown", [], True):
            with self.assertRaises(WireError):
                issue_checkpoint(_GRAPH, name)
        with self.assertRaises(WireError):
            issue_checkpoint(_GRAPH, "qa", unavailable=["qa", "qa"])
        desk, wire = self.setup_pair("snapshot")
        pin = issue_checkpoint(_REVIEWED, "qa", scope="snapshot")
        for bad in (
            pin | {"snapshot": 1},
            pin | {"snapshot": "0" * 63},
            pin | {"writers": {}},
            pin | {"snapshot": None},
        ):
            with self.assertRaises(WireError):
                desk.receive_notice(wire, request=_ID, checkpoint=bad)

    def test_checkpoint_index_is_shared_and_contains_only_hashes(self):
        desk, _ = self.setup_pair("inputs", before=_GRAPH, reviewed=_GRAPH)
        desk.register(_GRAPH, _GRAPH, "qa", request="other", receive="desk", guard="network")
        desk.publish(_NOTE, expected_revision=1)
        with closing(sqlite3.connect(desk.path)) as db:
            rows = db.execute(
                "SELECT node,agent,length(chain),relevant FROM guard_history ORDER BY node,agent"
            ).fetchall()
        self.assertEqual(
            rows,
            [
                ("build", "backup", 0, 1),
                ("build", "ci", 64, 1),
                ("build", "editor", 0, 0),
                ("docs", "writer", 32, 1),
            ],
        )
        self.assertNotIn(b"Checked on device", desk.path.read_bytes())


class CheckpointCliTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sender = self.root / "sender.db"
        self.desk = self.root / "desk.db"
        self.req = ["--request", _ID]
        for path in (self.desk, self.sender):
            self.command("inbox", "publish", path, _B, "--expect-revision", "0")
        self.command(
            "inbox",
            "register",
            self.desk,
            _A,
            _B,
            "qa",
            *self.req,
            "--receive",
            "desk",
            "--guard",
            "inputs",
        )
        self.command("inbox", "register", self.sender, _A, _B, "qa", *self.req, "--notify", "desk")
        reply = self.command("reply", _A, _B, "qa", *self.req)
        self.command("inbox", "deliver", self.sender, "-", *self.req, data=reply)
        self.wire = self.command("inbox", "prepare-notice", self.sender, *self.req, "--wire")
        self.delivery = ["inbox", "receive-notice", self.desk, "-", *self.req]

    def command(self, *args, data=b"", code=0):
        run = subprocess.run(
            [sys.executable, "-m", "premisewire", *args],
            input=data,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(run.returncode, code, run.stderr)
        if code == 2:
            self.assertTrue(run.stderr)
            self.assertNotIn(b"Traceback", run.stderr)
            self.assertFalse(run.stdout)
        else:
            self.assertFalse(run.stderr)
            self.assertEqual(run.stdout, canonical(json.loads(run.stdout)).encode() + b"\n")
        return run.stdout

    def test_ordered_route_reopens_without_accepting_a_delayed_pin(self):
        path = self.root / "ordered.db"
        self.command("inbox", "publish", path, _B, "--expect-revision", "0")
        self.command(
            "inbox",
            "register",
            path,
            _A,
            _B,
            "qa",
            *self.req,
            "--receive",
            "desk",
            "--guard",
            "inputs",
            "--ordered",
        )
        pin = self.root / "pin.json"

        def attempt(source, epoch):
            pin.write_bytes(
                self.command(
                    "issue-checkpoint", source, "qa", "--scope", "inputs", "--epoch", str(epoch)
                )
            )
            return json.loads(
                self.command(
                    "inbox",
                    "receive-notice",
                    path,
                    "-",
                    *self.req,
                    "--checkpoint",
                    pin,
                    data=self.wire,
                    code=1,
                )
            )

        self.assertEqual(attempt(_C, 2)["gate"]["state"], "behind")
        retry = attempt(_B, 1)
        self.assertEqual(retry["gate"]["state"], "older")
        self.assertEqual(retry["gate"]["minimum_epoch"], 2)
        self.assertIsNone(retry["ack"])

    def test_no_bypass_on_restart_and_held_then_stale(self):
        pin = self.root / "pin.json"
        self.command(*self.delivery, data=self.wire, code=2)
        self.command(*self.delivery, "--checkpoint", "-", data=self.wire, code=2)
        for data in (
            b"\xff",
            b" " * (MAX_CHECKPOINT + 1),
            self.command("issue-checkpoint", _B, "qa"),
        ):
            pin.write_bytes(data)
            self.command(*self.delivery, "--checkpoint", pin, data=self.wire, code=2)
        pin.write_bytes(self.command("issue-checkpoint", _C, "qa", "--scope", "inputs"))
        first = json.loads(
            self.command(*self.delivery, "--checkpoint", pin, data=self.wire, code=1)
        )
        self.assertEqual(first["outcome"], "held")
        self.assertEqual(first["gate"]["behind"], ["build"])
        self.assertIsNone(first["ack"])
        self.command("inbox", "publish", self.desk, _C, "--expect-revision", "1")
        result = json.loads(
            self.command(*self.delivery, "--checkpoint", pin, data=self.wire, code=1)
        )
        self.assertEqual(result["outcome"], "stale")
        self.assertEqual(result["gate"]["state"], "ready")
        self.assertIsNone(result["ack"])

    def test_canonical_inputs_can_travel_on_separate_channels(self):
        notice = self.root / "message.json"
        notice.write_bytes(self.wire)
        args = ["inbox", "receive-notice", self.desk, notice, *self.req, "--checkpoint", "-"]
        for scope in SCOPES:
            packet = self.command(
                "issue-checkpoint", "-", "qa", "--scope", scope, data=_B.read_bytes()
            )
            self.assertEqual(json.loads(packet), issue_checkpoint(_REVIEWED, "qa", scope=scope))
        missing = self.command(
            "issue-checkpoint", _B, "qa", "--scope", "inputs", "--unavailable", "build"
        )
        held = json.loads(self.command(*args, data=missing, code=1))
        self.assertEqual(held["gate"]["unavailable"], ["build"])
        packet = self.command("issue-checkpoint", _B, "qa", "--scope", "inputs")
        result = json.loads(self.command(*args, data=packet))
        self.assertEqual(result["outcome"], "recorded")
        self.assertEqual(
            result["completion"]["checkpoint"], hashlib.sha256(packet.rstrip()).hexdigest()
        )
        self.assertEqual(
            json.loads(self.command(*args, data=packet, code=1))["outcome"], "duplicate"
        )
