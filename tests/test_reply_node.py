"""Check Node issue and delivery against independent Python replay of the same histories."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from experiments.receiver.cases import cases
from premisewire import canonical, capture_network, issue_reply, trace_network, verify_reply

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_EXAMPLE = _ROOT / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_EXAMPLE / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { issueReply, verifyReply } from './integrations/node/reply.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
    const issue = ([, review, , first, middle, , node, request]) =>
      issueReply(review, first, middle, node, request);
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _pair(before, after, unavailable=()):
    trace = trace_network(before, after, unavailable=unavailable)
    return canonical(trace), capture_network(after, unavailable=unavailable)["fingerprint"]


def _delivery(before, reviewed, latest, node, request, at_review=(), now=()):
    reply = issue_reply(before, reviewed, node, request=request, unavailable=at_review)
    result = verify_reply(
        reply,
        node,
        request=request,
        before=before,
        reviewed=reviewed,
        latest=latest,
        reviewed_unavailable=at_review,
        unavailable=now,
    )
    first = capture_network(before)["fingerprint"]
    review, middle = _pair(before, reviewed, at_review)
    last, end = _pair(before, latest, now)
    return [canonical(reply), review, last, first, middle, end, node, request], result


@unittest.skipUnless(_supported(), "Node.js 22+ required for reply verification")
class ReplyNodeTest(unittest.TestCase):
    def check(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + script],
            input=json.dumps(data),
            cwd=_ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_step_at_issue_and_at_delivery(self):
        rows, refused = [], []
        for case in cases():
            start, end, node = case["before"], case["after"], case["target"]
            request, missing = case["id"], case["unavailable"]
            args, result = _delivery(start, start, end, node, request, now=missing)
            self.assertEqual(result["required_action"], case["expected"])
            rows.append((args, result))
            if case["status"] is None:
                refused.append([args[2], args[3], args[5], node, request])
            else:
                rows.append(_delivery(start, end, end, node, request, missing, missing))
            if case["status"] in ("unknown", "conflict", "refuted"):
                trace, pin = _pair(end, end)
                refused.append([trace, pin, pin, node, request])
        self.assertEqual((len(rows), len(refused)), (108, 36))
        self.check(
            [rows, refused],
            """
            for (const [args, expected] of data[0]) {
              assert.equal(JSON.stringify(issue(args)), args[0]);
              assert.deepEqual(verifyReply(...args), expected);
              const bytes = args.map((v, i) => i < 3 ? Buffer.from(v + '\\n') : v);
              assert.equal(JSON.stringify(issue(bytes)), args[0]);
              assert.deepEqual(verifyReply(...bytes), expected);
            }
            for (const args of data[1]) assert.throws(() => issueReply(...args));
            """,
        )

    def test_same_action_out_of_order_blocked_and_unrelated(self):
        old = _delivery(_BEFORE, _REVIEWED, _LATEST, "qa", "old", at_review=["docs"])
        newer = _delivery(_BEFORE, _LATEST, _LATEST, "qa", "new")
        other = _delivery(_BEFORE, _REVIEWED, _LATEST, "support", "r" * 48)
        blocked = _delivery(
            _BEFORE, _REVIEWED, _LATEST, "coordinator", "later", now=["build", "qa", "docs"]
        )
        self.assertTrue(old[1]["same_action"])
        self.assertEqual(old[1]["state"], "stale")
        self.assertTrue(other[1]["current"])
        self.assertFalse(other[1]["same_snapshot"])
        self.assertEqual(blocked[1]["missing"], ["build", "qa"])
        self.check(
            [newer, old, blocked, other, newer],
            """
            for (const [args, expected] of data) {
              assert.equal(JSON.stringify(issue(args)), args[0]);
              assert.deepEqual(verifyReply(...args), expected);
            }
            const fresh = data[0][0], late = data[1][0];
            assert.throws(() => verifyReply(late[0], ...fresh.slice(1)));
            """,
        )

    def test_binding_and_wire_errors(self):
        args, _ = _delivery(_BEFORE, _REVIEWED, _LATEST, "qa", "review_1")
        self.check(
            args,
            """
            const [wire, review, last, first, middle, end, node, request] = data;
            const replace = (i, v) => data.map((x, j) => i === j ? v : x);
            const reply = JSON.parse(wire);
            for (const key of Object.keys(reply)) {
              const changed = JSON.stringify({ ...reply, [key]: null });
              assert.throws(() => verifyReply(...replace(0, changed)));
            }
            const reordered = JSON.stringify(Object.fromEntries(Object.entries(reply).reverse()));
            for (const bad of [reply, wire + '\\n\\n', ' ' + wire, wire + '\\r\\n', reordered,
                               '{"action":"refresh",' + wire.slice(1),
                               Buffer.from('\\uFEFF' + wire), Buffer.from([0xff])]) {
              assert.throws(() => verifyReply(...replace(0, bad)));
            }
            for (const [i, v] of [[3, middle], [4, end], [5, first], [6, 'build'], [7, 'other']]) {
              assert.throws(() => verifyReply(...replace(i, v)));
            }
            for (const [i, trace] of [[1, review], [2, last]]) {
              const changed = JSON.parse(trace);
              changed.nodes.docs.origins = ['qa'];
              assert.throws(() => verifyReply(...replace(i, JSON.stringify(changed))));
            }
            for (const bad of [null, true, [], '', 'R', '1', 'r.z', 'r\\n', 'r'.repeat(49)]) {
              assert.throws(() => issueReply(review, first, middle, node, bad));
            }
            for (const bad of ['missing', 'constructor', [node], false, null]) {
              assert.throws(() => issueReply(review, first, middle, bad, request));
            }
            """,
        )
