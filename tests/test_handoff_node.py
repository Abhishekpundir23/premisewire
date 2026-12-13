"""Check wire records from Python inboxes against the read-only Node client."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import ReplyInbox, canonical, capture_network, issue_reply, trace_network

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_DIR = _ROOT / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { verifyNotice, verifyAcknowledgement, verifyRetirement } from './integrations/node/handoff.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _records(node="qa", request="review-29", destination="desk", unavailable=()):
    review = dict(
        before=_BEFORE, reviewed=_REVIEWED, node=node, request=request, unavailable=unavailable
    )
    trace = canonical(trace_network(_BEFORE, _REVIEWED, unavailable=unavailable))
    first = capture_network(_BEFORE)["fingerprint"]
    with TemporaryDirectory() as directory:
        sender = ReplyInbox(Path(directory) / "sender.db")
        recipient = ReplyInbox(Path(directory) / "recipient.db")
        for box in (sender, recipient):
            box.publish(_REVIEWED, expected_revision=0, unavailable=unavailable)
        sender.register(**review, notify=destination)
        recipient.register(**review, receive=destination)
        middle = sender.checkpoint()["snapshot"]
        sender.deliver(issue_reply(**review), request=request)
        notice = canonical(sender.prepare_notice(request)["notice"])

        checks = []
        for source, missing in ((_REVIEWED, unavailable), (_LATEST, ()), (_LATEST, ("build",))):
            revision = recipient.checkpoint()["revision"]
            head = recipient.publish(source, expected_revision=revision, unavailable=missing)
            latest = canonical(trace_network(_BEFORE, source, unavailable=missing))
            result = recipient.receive_notice(notice, request=request)
            args = [
                notice,
                trace,
                latest,
                first,
                middle,
                head["snapshot"],
                node,
                request,
                destination,
            ]
            checks.append([args, result["delivery"]])

        # Retrieve the historical acknowledgement after the last evidence change.
        ack = canonical(recipient.notice_ack(request))
        sender.acknowledge(ack, request=request)
        # Use the same initial request in a separate history where replacement
        # wins before receipt. Only the terminal record format should differ.
        alternate = ReplyInbox(Path(directory) / "alternate.db")
        alternate.publish(_REVIEWED, expected_revision=0, unavailable=unavailable)
        alternate.register(**review, receive=destination)
        alternate.register(**(review | {"request": "other"}), receive=destination, replaces=request)
        retired = canonical(alternate.notice_retirement(request))
        binding = [trace, first, middle, node, request, destination]
        return dict(checks=checks, ack=[ack, *binding], retired=[retired, *binding])


@unittest.skipUnless(_supported(), "Node.js 22+ required for notice verification")
class HandoffNodeTest(unittest.TestCase):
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

    def test_live_and_historical_records_match_python(self):
        qa = _records()
        self.assertEqual(
            [result["state"] for _, result in qa["checks"]], ["current", "stale", "blocked"]
        )
        self.check(
            [qa, _records("support", "r" * 48, "d" * 48), _records("release")],
            r"""
            const bytes = (args, count) => args.map((v, i) =>
              i < count ? new Uint8Array(Buffer.from(v + '\n')) : v);
            for (const {checks, ack, retired} of data) {
              for (const [args, expected] of checks) {
                assert.deepEqual(verifyNotice(...args), expected);
                assert.deepEqual(verifyNotice(...bytes(args, 3)), expected);
              }
              assert.equal(verifyAcknowledgement(...ack), true);
              assert.equal(verifyAcknowledgement(...bytes(ack, 2)), true);
              assert.equal(verifyRetirement(...retired), true);
              assert.equal(verifyRetirement(...bytes(retired, 2)), true);
              assert.deepEqual(JSON.parse(retired[0]), {
                ...JSON.parse(ack[0]), format: 'premisewire/notice-retired/1'
              });
              assert.throws(() => verifyAcknowledgement(...retired));
              assert.throws(() => verifyRetirement(...ack));
            }
            """,
        )

    def test_pins_destination_and_exact_message_bytes(self):
        self.check(
            [_records(), _records(unavailable=("docs",))],
            r"""
            const [a, b] = data;
            const wire = a.checks[1][0], other = b.checks[1][0];
            // Hiding an unrelated source leaves the QA receipt unchanged but
            // changes the original review fingerprint committed to by both IDs.
            assert.equal(JSON.parse(wire[0]).receipt, JSON.parse(other[0]).receipt);
            assert.throws(() => verifyNotice(wire[0], ...other.slice(1)));
            assert.throws(() => verifyAcknowledgement(a.ack[0], ...b.ack.slice(1)));
            assert.throws(() => verifyRetirement(a.retired[0], ...b.retired.slice(1)));

            const check = (verify, args, changes) => {
              const replace = (i, value) => args.map((x, j) => i === j ? value : x);
              const raw = args[0], record = JSON.parse(raw);
              const reversed = JSON.stringify(Object.fromEntries(Object.entries(record).reverse()));
              for (const bad of [record, raw + '\n\n', ' ' + raw, raw + '\r\n', reversed,
                                '{"request":"review-29",' + raw.slice(1),
                                Buffer.from('\uFEFF' + raw), Buffer.from([0xff])]) {
                assert.throws(() => verify(...replace(0, bad)));
              }
              for (const key of Object.keys(record)) {
                assert.throws(() => verify(...replace(0, JSON.stringify({...record, [key]: null}))));
              }
              for (const [i, v] of changes) assert.throws(() => verify(...replace(i, v)));
              for (const bad of ['', 'Wrong', 'a.b', 'r'.repeat(49), null, ['desk'], 'other']) {
                assert.throws(() => verify(...replace(args.length - 1, bad)));
              }
            };
            check(verifyNotice, wire, [
              [1, wire[2]], [2, wire[1]], [3, wire[4]], [4, wire[5]], [5, wire[3]],
              [6, 'support'], [7, 'new-request']
            ]);
            const changes = [
              [1, wire[2]], [2, wire[4]], [3, wire[5]], [4, 'support'], [5, 'new-request']
            ];
            check(verifyAcknowledgement, a.ack, changes);
            check(verifyRetirement, a.retired, changes);
            """,
        )
