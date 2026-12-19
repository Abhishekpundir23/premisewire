"""Portable policy evaluation, exact delivery, disagreement and rollout safety."""

import json
import random
import shutil
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.interval.corpus import cases
from experiments.policy_exchange import GOAL, PINS, ROOT, study
from premisewire import WireError, canonical, evaluate, parse
from premisewire.interval_policy import (
    KINDS,
    MAX_DELIVERY,
    interval_decision,
    offer_interval,
    verify_interval,
)

HEADER = (
    b"wire 1 demo\nsource observer interval.checked checks.pass checks.steady citation.matches\n"
)
POLICIES = ROOT / "examples" / "policies"
NODE = shutil.which("node")


def host(c, raw, goal=GOAL):
    return dict(
        case_id=c.feed["case"],
        opening=c.opening,
        expected=c.feed["digest"],
        grant=c.grant,
        policy_digest=sha256(raw).hexdigest(),
        goal=goal,
    )


class Reader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = cases()
        cls.steady = cls.records[13]
        cls.failure = cls.records[14]
        cls.v1, cls.v2 = [(POLICIES / f"{v}.pw").read_bytes() for v in ("v1", "v2")]

    def test_update_can_reverse_or_preserve_status_and_invalidates_both(self):
        for case, before in [(self.steady, "refuted"), (self.failure, "supported")]:
            h = host(case, self.v1)
            first = interval_decision(case.feed, self.v1, **h)
            self.assertEqual(first["status"], before)
            second = interval_decision(case.feed, self.v2, **host(case, self.v2))
            self.assertEqual(second["status"], "supported")
            self.assertIn("replacement", second["fired"])
            for kind in KINDS:
                packet = offer_interval(case.feed, self.v1, kind, **h)
                self.assertLessEqual(len(packet), MAX_DELIVERY)
                self.assertEqual(verify_interval(packet, case.feed, self.v1, kind, **h), first)
                if kind == "stamp":
                    self.assertEqual(len(packet), 32)
                    self.assertEqual(
                        packet,
                        sha256(
                            b"premisewire/interval-decision/1\n"
                            + (canonical(first) + "\n").encode()
                        ).digest(),
                    )
                elif kind == "program":
                    self.assertEqual(evaluate(*parse(packet.decode()), GOAL)["status"], before)
                else:
                    self.assertEqual(json.loads(packet), first)
                for wrong in (None, packet[:-1], packet + b"\n", bytearray(packet)):
                    with self.assertRaisesRegex(WireError, "delivery differs"):
                        verify_interval(wrong, case.feed, self.v1, kind, **h)
                with self.assertRaisesRegex(WireError, "delivery differs"):
                    verify_interval(packet, case.feed, self.v2, kind, **host(case, self.v2))
                with self.assertRaisesRegex(WireError, "approved digest"):
                    verify_interval(packet, case.feed, self.v2, kind, **h)

    def test_an_untrusted_program_is_never_an_alternate_rule_source(self):
        c = self.steady
        h = host(c, self.v1)
        doc = offer_interval(c.feed, self.v1, "program", **h)
        changed = doc.replace(b"!review.required", b"review.required")
        self.assertEqual(evaluate(*parse(changed.decode()), GOAL)["status"], "supported")
        with self.assertRaisesRegex(WireError, "delivery differs"):
            verify_interval(changed, c.feed, self.v1, "program", **h)

    def test_conflict_blocks_descendants_and_delivery_binds_to_goal(self):
        raw = (
            HEADER
            + b"""rule both !review.required <- !citation.matches
rule yes review.required <- checks.steady
rule one escalate <- review.required
rule two !escalate <- !review.required
"""
        )
        c = self.steady
        expected = host(c, raw)
        self.assertEqual(interval_decision(c.feed, raw, **expected)["status"], "conflict")
        other = host(c, raw, "escalate")
        result = interval_decision(c.feed, raw, **other)
        self.assertEqual((result["status"], result["fired"]), ("unknown", ["both", "yes"]))
        for kind in KINDS:
            packet = offer_interval(c.feed, raw, kind, **expected)
            with self.assertRaisesRegex(WireError, "delivery differs"):
                verify_interval(packet, c.feed, raw, kind, **other)

    def test_denial_precedes_history_policy_and_stamp_access(self):
        for grant in ("none", "status", "receipt"):
            opts = dict(
                case_id=None,
                expected=None,
                opening=None,
                grant=grant,
                policy_digest=None,
                goal=None,
            )
            self.assertEqual(interval_decision(None, None, **opts), {"action": "deny"})
            self.assertIsNone(offer_interval(None, None, "stamp", **opts))
            self.assertEqual(verify_interval(None, None, None, "stamp", **opts), {"action": "deny"})
        with self.assertRaises(WireError):
            interval_decision(None, None, **(opts | dict(grant="all")))

    def test_bounded_canonical_event_free_profile(self):
        c = self.steady
        for bad in (
            self.v1[:-1],
            self.v1 + b"\n",
            self.v1 + b"# comment\n",
            self.v1.replace(b" ", b"  ", 1),
            self.v1 + b'observer:1 + checks.pass "foreign"\n',
            self.v1.replace(b"observer", b"other"),
            b"\xef\xbb\xbf" + self.v1,
            b"x" * 8193,
            HEADER,
            HEADER + b"rule a review.required <- missing\n",
            self.v1 + b"rule cycle z <- z\n",
            HEADER
            + b"".join(
                f"rule id{i} review.required <- interval.checked\n".encode() for i in range(33)
            ),
        ):
            with self.subTest(raw=bad[:60]), self.assertRaises(WireError):
                interval_decision(c.feed, bad, **host(c, bad))
        for goal in ("checks.pass", "!review.required", "absent", None):
            with self.assertRaises(WireError):
                interval_decision(c.feed, self.v1, **host(c, self.v1, goal))
        with self.assertRaises(WireError):
            offer_interval(c.feed, self.v1, "other", **host(c, self.v1))

    @unittest.skipUnless(NODE, "requires Node")
    def test_seeded_dags_match_on_unseen_policies(self):
        rng = random.Random(450)
        rows = []
        for i in range(64):
            c = self.records[i % 12]
            inputs = ["interval.checked", "checks.pass", "checks.steady", "citation.matches"]
            lines = []
            for j in range(1 + i % 8):
                for k in range(1 + i % 3):
                    head = rng.choice(["", "!"]) + f"g{j}"
                    body = " & ".join(
                        rng.choice(["", "!"]) + a for a in rng.sample(inputs, rng.randint(1, 3))
                    )
                    lines.append(f"rule r{j}-{k} {head} <- {body}\n")
                inputs.append(f"g{j}")
            rng.shuffle(lines)
            rules = HEADER + "".join(lines).encode()
            h = host(c, rules, inputs[-1])
            answer = interval_decision(c.feed, rules, **h)
            js = dict(h)
            js["caseId"] = js.pop("case_id")
            js["policyDigest"] = js.pop("policy_digest")
            rows.append([c.feed, rules.decode(), js, answer])
        script = """
import { intervalDecision } from './integrations/node/interval-policy.mjs';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
for(const [feed,rules,host,expected] of JSON.parse(readFileSync(0,'utf8'))) {
  assert.deepEqual(intervalDecision(feed,Buffer.from(rules),host),expected);
}
"""
        subprocess.run(
            [NODE, "--input-type=module", "-e", script],
            cwd=ROOT,
            input=canonical(rows).encode(),
            check=True,
            timeout=20,
        )

    def test_cli_sends_exact_bytes_and_gates_files(self):
        c = self.steady
        folder = Path(self.enterContext(TemporaryDirectory()))
        for name, value in [("opening", c.opening), ("feed", c.feed)]:
            (folder / name).write_text(canonical(value) + "\n")

        def run(*flags, stdin=b"", grant="both", rules="v1"):
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "premisewire",
                    "observer",
                    "policy",
                    folder / "feed",
                    "--opening",
                    folder / "opening",
                    "--case",
                    c.feed["case"],
                    "--expected",
                    c.feed["digest"],
                    "--grant",
                    grant,
                    "--rules",
                    POLICIES / f"{rules}.pw",
                    "--policy-digest",
                    PINS[rules],
                    "--goal",
                    GOAL,
                    *flags,
                ],
                input=stdin,
                capture_output=True,
                timeout=15,
            )

        local = run()
        self.assertEqual(json.loads(local.stdout)["status"], "refuted")
        for kind in KINDS:
            send = run("--send", kind)
            self.assertEqual((send.returncode, send.stderr), (0, b""))
            self.assertEqual(send.stdout, offer_interval(c.feed, self.v1, kind, **host(c, self.v1)))
            good = run("--verify", kind, "--message", "-", stdin=send.stdout)
            self.assertEqual((good.returncode, good.stdout), (0, local.stdout))
            bad = run("--verify", kind, "--message", "-", stdin=send.stdout, rules="v2")
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
            self.assertIn(b"delivery differs", bad.stderr)
        for flags in [
            ("--verify", "json"),
            ("--message", "-"),
            ("--goal", "other"),
            ("--send", "stamp", "--verify", "stamp"),
        ]:
            bad = run(*flags)
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
        (folder / "feed").unlink()
        denied = run("--send", "program", grant="none")
        self.assertEqual((denied.returncode, denied.stdout, denied.stderr), (1, b"", b""))
        denied = run("--verify", "stamp", "--message", "missing", grant="status")
        self.assertEqual((denied.returncode, denied.stdout), (1, b'{"action":"deny"}\n'))


@unittest.skipUnless(NODE, "requires Node")
class Exchange(unittest.TestCase):
    def test_node_standalone_vectors(self):
        subprocess.run(
            [NODE, "--test", "integrations/node/interval-policy.test.mjs"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=25,
        )

    def test_two_way_replay_and_real_control_costs(self):
        report = study()
        self.assertEqual(report["counts"], dict(accepted=144, stale=30, denied=6, withheld=6))
        rows = report["rows"]
        self.assertEqual(
            sum(
                r["outcome"] == "stale" and r["sent"]["status"] == r["live"]["status"] for r in rows
            ),
            15,
        )
        for r in rows:
            for d in (r["sent"], r["live"]):
                if d["grant"] != "both":
                    self.assertEqual([d["truth"], d["steps"], d["status"]], [{}, [], "denied"])
            if r["outcome"] == "withheld":
                self.assertFalse(any(r["bytes"].values()))
        costs = report["cost"] | {"digest": report["digest_control"]}
        for kind, values in costs.items():
            self.assertEqual(values["receiver"], 174)
            self.assertEqual(values["sender"], 0 if kind in ("direct", "local") else 180)
            self.assertEqual(values["payload"], sum(r["bytes"][kind] for r in rows))
            self.assertEqual(values["total"], values["inputs"] + values["payload"])
        self.assertEqual(costs["stamp"]["payload"], 32 * 180)
        self.assertEqual(
            costs["stamp"]["inputs"] - costs["digest"]["inputs"],
            2 * sum(len(s.encode()) for s in report["rules"].values()),
        )
