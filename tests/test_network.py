"""Agreement, provenance and malformed histories at a network boundary."""

import copy
import json
import unittest
from pathlib import Path

from premisewire import (
    WireError,
    canonical,
    capture_network,
    explain_network,
    trace_network,
    verify_trace,
)
from premisewire.protocol import MAX_BYTES, _hash

_EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "network"
_BEFORE, _AFTER = (_EXAMPLE.joinpath(k + ".pwn").read_text() for k in ("before", "after"))
_ROOT = """network 1 example
node build result
wire 1 build
source ci result note
source qa result
ci:1 + result "First pass"
"""
_FOLLOW = """node relay passed
use build as passed
wire 1 relay
node relay2 passed
use relay as passed
wire 1 relay2
node downstream ready
use build as first
use relay2 as second
wire 1 delivery
rule ship ready <- first & second
rule reject !ready <- !first
"""


def _wide(count, events):
    text = "network 1 shared\n"
    for index in range(count):
        text += f"node test{index} pass\nwire 1 s.{index}\nsource ci pass\n"
        if events:
            text += 'ci:1 + pass "OK"\n'
    text += "node all ready\n"
    text += "".join(f"use test{i} as t{i}\n" for i in range(count))
    text += "wire 1 all\n"
    text += "".join(f"rule r{i} ready <- t{i}\n" for i in range(count))
    return text


class NetworkTest(unittest.TestCase):
    def test_one_origin_two_routes_and_an_independent_branch(self):
        report = trace_network(_BEFORE, _AFTER)
        self.assertEqual(report["before"], capture_network(_BEFORE))
        self.assertEqual(report["after"], capture_network(_AFTER))
        self.assertEqual(report["changed"], ["build", "coordinator", "release"])
        self.assertEqual(report["renew"], ["qa"])
        self.assertEqual(report["current"], ["docs", "support"])
        self.assertEqual(report["review"], ["build", "coordinator", "qa", "release"])
        self.assertEqual(
            report["nodes"]["coordinator"],
            {
                "state": "changed",
                "local_changed": False,
                "via": ["qa", "release"],
                "origins": ["build"],
                "missing": [],
            },
        )
        for side, state in (("before", "supported"), ("after", "refuted")):
            capture = report[side]
            self.assertEqual(capture["nodes"]["coordinator"]["status"], state)
            self.assertEqual(capture["nodes"]["qa"]["status"], "supported")
            self.assertEqual(
                capture["fingerprint"],
                _hash({k: v for k, v in capture.items() if k != "fingerprint"}),
            )
        a, b = (report[side]["nodes"] for side in ("before", "after"))
        self.assertEqual(a["qa"]["local"], b["qa"]["local"])
        self.assertEqual(a["qa"]["snapshot"], b["qa"]["snapshot"])
        self.assertNotEqual(a["qa"]["receipt"], b["qa"]["receipt"])
        self.assertNotEqual(a["docs"]["snapshot"], b["docs"]["snapshot"])
        self.assertEqual(a["docs"]["receipt"], b["docs"]["receipt"])
        self.assertNotIn("different branch", canonical(report))
        self.assertNotIn("ci:1", canonical(report))
        self.assertEqual(
            explain_network(_BEFORE, _AFTER, "coordinator")["sets"], [["build:checks.pass"]]
        )

    def test_order_invariant_capture_and_replay(self):
        first = _ROOT + 'qa:1 + result "Confirmed"\n' + _FOLLOW
        parts = first.split("node ")
        reordered = parts[0] + "".join("node " + row for row in reversed(parts[1:]))
        reordered = reordered.replace(
            'ci:1 + result "First pass"\nqa:1 + result "Confirmed"',
            'qa:1 + result "Confirmed"\nci:1 + result "First pass"',
        )
        reordered = reordered.replace(
            "use build as first\nuse relay2 as second", "use relay2 as second\nuse build as first"
        )
        reordered = reordered.replace("first & second", "second & first")
        self.assertEqual(capture_network(first), capture_network(reordered))
        self.assertEqual(trace_network(first, reordered)["review"], [])
        self.assertEqual(trace_network(first, first), trace_network(reordered, first))

    def test_direct_alias_preserves_conflict_then_blocks_both_rules(self):
        first = _ROOT + _FOLLOW
        next_doc = _ROOT + 'qa:1 + !result "A dispute"\n' + _FOLLOW
        trace = trace_network(first, next_doc)
        for name in ("build", "relay", "relay2"):
            self.assertEqual(trace["after"]["nodes"][name]["status"], "conflict")
        self.assertEqual(trace["after"]["nodes"]["downstream"]["status"], "unknown")
        for name in trace["nodes"]:
            explanation = explain_network(first, next_doc, name)
            self.assertEqual(explanation["sets"], [["build:result"]])
            self.assertEqual(explanation["after"], trace["after"]["nodes"][name]["status"])
        resolved = next_doc.replace(
            "node relay passed", 'qa:2 - qa:1 "Withdraw"\nnode relay passed'
        )
        self.assertEqual(trace_network(first, resolved)["review"], [])
        self.assertEqual(len(trace_network(next_doc, resolved)["changed"]), 4)

    def test_unknown_and_renewal_propagate_without_a_positive_or_negative_assertion(self):
        source = """network 1 evidence
node report ready
wire 1 report
source ci checked released
rule needs_both ready <- checked & released
"""
        use = "node watcher ok\nuse report as ok\nwire 1 watcher\n"
        first = source + use
        second = source + 'ci:1 + checked "Checked"\n' + use
        third = source + 'ci:1 + checked "Checked"\nci:2 + checked "Confirmed"\n' + use
        for a, b in [(first, second), (second, third)]:
            reply = trace_network(a, b)
            self.assertEqual(reply["renew"], ["report", "watcher"])
            self.assertEqual(reply["after"]["nodes"]["watcher"]["status"], "unknown")
            self.assertTrue(reply["after"]["nodes"]["watcher"]["receipt"])
            self.assertEqual(explain_network(a, b, "watcher")["sets"], [])

    def test_unavailable_is_distinct_from_unknown(self):
        absent = ("build", "release")
        report = trace_network(_BEFORE, _AFTER, unavailable=iter(absent))
        self.assertEqual(report["blocked"], ["build", "coordinator", "qa", "release"])
        self.assertEqual(report["nodes"]["coordinator"]["missing"], list(absent))
        self.assertEqual(report["nodes"]["coordinator"]["origins"], list(absent))
        self.assertEqual(report["after"], capture_network(_AFTER, unavailable=reversed(absent)))
        for name in report["blocked"]:
            row = report["after"]["nodes"][name]
            self.assertIsNone(row["status"])
            self.assertIsNone(row["receipt"])
            self.assertEqual(row["local"] is None, name in absent)
            self.assertEqual(report["nodes"][name]["local_changed"] is None, name in absent)
            with self.assertRaisesRegex(WireError, "unavailable"):
                explain_network(_BEFORE, _AFTER, name, unavailable=absent)
        unaffected = explain_network(_BEFORE, _AFTER, "support", unavailable=absent)
        self.assertEqual(unaffected["after_snapshot"], report["after"]["fingerprint"])
        self.assertEqual(unaffected["after"], "supported")
        with self.assertRaises(WireError):
            verify_trace(report, before=_BEFORE, after=_AFTER)

    def test_incompatible_sessions_policy_link_goal_or_duplicate_event(self):
        for invalid in (
            _BEFORE.replace("parcel.42", "other.42"),
            _BEFORE.replace("wire 1 ci.42", "wire 1 ci.43"),
            _BEFORE.replace("rule ready package.ready", "rule ready2 package.ready"),
            _BEFORE.replace("use release as packaged", "use docs as packaged"),
            _BEFORE.replace("node build checks.pass", "node build notes"),
            _BEFORE.replace("ci:1 + checks.pass", "ci:1 + !checks.pass"),
            _BEFORE.replace("Run 28 passed", "Run 18 passed"),
            _BEFORE.replace("node qa ", 'ci:1 + checks.pass "Run 28 passed"\nnode qa '),
            _BEFORE.partition("node support")[0],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(WireError):
                trace_network(_BEFORE, invalid, unavailable=["build"])
        with self.assertRaisesRegex(WireError, "not a prefix"):
            trace_network(_AFTER, _BEFORE)
        with self.assertRaisesRegex(WireError, "not a prefix"):
            explain_network(_AFTER, _BEFORE, "support")

    def test_validate_language_and_link_boundaries(self):
        invalid = (
            None,
            [],
            "",
            "network 2 wrong",
            "network 1 empty\n",
            "#" * (MAX_BYTES + 1),
            "network 1 x\nsource qa a",
            _ROOT.replace("build result", "build other"),
            _ROOT + "node build result\n",
            _ROOT + "node Bad good\n",
            _ROOT + "node observer ok\nwire 1 build\nsource reader ok",
            _ROOT + "node observer ok\nuse absent as ok\nwire 1 observer",
            _ROOT + "node observer ok\nuse observer as ok\nwire 1 observer",
            _ROOT + "node observer ok\nuse build as ok\nuse build as also\nwire 1 observer",
            _ROOT + "node observer ok\nuse build as ok\nuse observer as ok\nwire 1 observer",
            _ROOT + "node observer ok\nuse build as ok\nwire 1 observer\nsource local ok",
            _ROOT + 'node observer ok\nuse build as ok\nwire 1 observer\nlinks:1 + ok "x"',
            _ROOT + "node observer ok\nuse build as unused\nwire 1 observer\nsource local ok",
            _ROOT + "node observer ok\nwire 1 observer\nsource links ok",
            _ROOT + "node observer ok\nwire 1 observer\nuse build as ok",
            _ROOT + "node observer ok\nuse build as ok",
            "network 1 loop\nnode a got\nuse b as got\nwire 1 a\n"
            "node b sent\nuse a as sent\nwire 1 b",
            _wide(32, False),
        )
        for text in invalid:
            with self.subTest(text=str(text)[:96]), self.assertRaises(WireError):
                capture_network(text)
        for bad in (None, "build", {}, ["missing"], [["build"]], ["build", "build"]):
            with self.assertRaises(WireError):
                capture_network(_ROOT, unavailable=bad)
        for name in ("unknown", None, []):
            with self.assertRaises(WireError):
                explain_network(_ROOT, _ROOT, name)

    def test_ties_bounded_search_and_network_limit(self):
        old, new = _wide(16, False), _wide(16, True)
        why = explain_network(old, new, "all")
        self.assertEqual(why["total"], 16)
        self.assertTrue(why["minimum"])
        self.assertTrue(why["truncated"])
        self.assertEqual(why["sets"], [[s] for s in sorted(why["changed"])[:8]])
        old, new = _wide(31, False), _wide(31, True)
        self.assertEqual(len(trace_network(old, new)["review"]), 32)
        why = explain_network(old, new, "all")
        self.assertEqual(len(why["changed"]), 31)
        self.assertEqual(why["sets"], [why["changed"]])
        self.assertFalse(why["minimum"])
        self.assertTrue(why["truncated"])
        self.assertIsNone(why["total"])

    def test_exact_replay_requires_every_field(self):
        correct = json.loads(canonical(trace_network(_BEFORE, _AFTER)))
        self.assertEqual(verify_trace(correct, before=_BEFORE, after=_AFTER), correct)
        for path, value in [
            (("nodes", "build", "local_changed"), 1),
            (("nodes", "coordinator", "origins"), ["qa", "release"]),
            (("review",), []),
            (("approve",), True),
            (("before", "nodes", "docs", "receipt"), "0" * 64),
            (("after", "nodes", "coordinator", "status"), "supported"),
            (("after", "fingerprint"), correct["before"]["fingerprint"]),
        ]:
            report = copy.deepcopy(correct)
            dest = report
            for key in path[:-1]:
                dest = dest[key]
            dest[path[-1]] = value
            with self.assertRaises(WireError):
                verify_trace(report, before=_BEFORE, after=_AFTER)
