"""Read historical Python acceptances and archive acknowledgements in Node."""

import hashlib
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from premisewire import (
    AcceptanceLog,
    ReplyInbox,
    canonical,
    capture_network,
    issue_reply,
    trace_network,
    verify_acceptance,
)

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_DIR = _ROOT / "examples" / "network"
_BEFORE, _REVIEWED, _LATEST = (
    (_DIR / f"{name}.pwn").read_text(encoding="utf-8") for name in ("before", "after", "latest")
)
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { verifyAcceptance, verifyAcceptanceAck } from './integrations/node/acceptance.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _pins(accepted, unavailable=()):
    return [
        canonical(trace_network(_BEFORE, _REVIEWED)),
        canonical(trace_network(_BEFORE, accepted, unavailable=unavailable)),
        capture_network(_BEFORE)["fingerprint"],
        capture_network(_REVIEWED)["fingerprint"],
        capture_network(accepted, unavailable=unavailable)["fingerprint"],
    ]


def _example(
    accepted=_REVIEWED, unavailable=(), revision=1, authority="builds", destination="desk"
):
    # Construct even the invalid cases with matching IDs. A check of the hash
    # alone would wrongly accept a decision on stale or unavailable evidence.
    pins = _pins(accepted, unavailable)
    reply = issue_reply(_BEFORE, _REVIEWED, "qa", request="review-29")
    fmt = "premisewire/acceptance/1"
    basis = [fmt, authority, destination, reply, revision, pins[-1]]
    key = hashlib.sha256(canonical(basis).encode()).hexdigest()
    route = dict(id=key, authority=authority, destination=destination)
    record = dict(**route, format=fmt, reply=reply, revision=revision, snapshot=pins[-1])
    ack = dict(**route, format="premisewire/acceptance-ack/1", request="review-29")
    args = [*pins, "qa", "review-29", authority, destination, revision]
    return canonical(record), canonical(ack), args


@unittest.skipUnless(_supported(), "Node.js 22+ required for acceptance verification")
class AcceptanceNodeTest(unittest.TestCase):
    def check(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _RUNNER + script],
            input=canonical(data),
            cwd=_ROOT,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_python_authority_and_archive_match_at_acceptance_even_after_correction(self):
        rows = []
        for node, accepted in (("qa", _REVIEWED), ("release", _REVIEWED), ("support", _LATEST)):
            with TemporaryDirectory() as temp:
                box = ReplyInbox(Path(temp) / "authority.db")
                archive = AcceptanceLog(Path(temp) / "archive.db")
                review = dict(before=_BEFORE, reviewed=_REVIEWED, node=node, request="review-29")
                box.publish(_REVIEWED, expected_revision=0)
                box.register(**review, authority="builds", archive="desk")
                head = box.publish(accepted, expected_revision=1)
                delivery = box.deliver(issue_reply(**review), request="review-29")
                record = delivery["acceptance"]
                box.publish(_LATEST, expected_revision=head["revision"])
                self.assertEqual(record, box.acceptance("review-29"))
                trusted = dict(
                    **review,
                    accepted=accepted,
                    authority="builds",
                    destination="desk",
                    revision=head["revision"],
                )
                expected = verify_acceptance(record, **trusted)
                stored = archive.record(record, **trusted)
                self.assertEqual(stored["outcome"], "archived")
                args = [*_pins(accepted), node, "review-29", "builds", "desk", head["revision"]]
                rows.append([canonical(record), canonical(stored["ack"]), args, expected])
        self.check(
            rows,
            r"""
            const bytes = wire => new Uint8Array(Buffer.from(wire + '\n'));
            for (const [wire, ack, args, expected] of data) {
              assert.deepEqual(verifyAcceptance(wire, ...args), expected);
              assert.equal(verifyAcceptanceAck(ack, ...args), true);
              const raw = args.map((v, i) => i < 2 ? bytes(v) : v);
              assert.deepEqual(verifyAcceptance(bytes(wire), ...raw), expected);
              assert.equal(verifyAcceptanceAck(bytes(ack), ...raw), true);
            }
            """,
        )

    def test_matching_hash_cannot_override_stale_or_invalid_acceptance(self):
        bad = [
            _example(accepted=_LATEST, revision=2),
            _example(unavailable=["build"], revision=2),
            _example(authority="Invalid"),
            _example(destination="d" * 49),
            *(_example(revision=n) for n in (0, -1, True, "1", 1.5, 2**53)),
        ]
        self.check(
            [_example(revision=2**53 - 1), bad],
            """
            const [[wire, ack, args], bad] = data;
            assert.equal(verifyAcceptance(wire, ...args).current, true);
            assert.equal(verifyAcceptanceAck(ack, ...args), true);
            for (const [record, response, params] of bad) {
              assert.throws(() => verifyAcceptance(record, ...params));
              assert.throws(() => verifyAcceptanceAck(response, ...params));
            }
            """,
        )

    def test_exact_wire_and_host_binding(self):
        self.check(
            _example(),
            r"""
            const [wire, ack, args] = data;
            const record = JSON.parse(wire);
            record.reply.action = 'keep';
            assert.throws(() => verifyAcceptance(JSON.stringify(record), ...args));
            for (const [verify, raw] of [[verifyAcceptance, wire], [verifyAcceptanceAck, ack]]) {
              const fields = JSON.parse(raw);
              const reversed = JSON.stringify(Object.fromEntries(Object.entries(fields).reverse()));
              for (const bad of [fields, reversed, raw + '\n\n', raw + '\r\n', ' ' + raw,
                                '{"authority":"builds",' + raw.slice(1), Buffer.from([0xff]),
                                Buffer.from('\uFEFF' + raw), JSON.stringify({...fields, extra: 1})]) {
                assert.throws(() => verify(bad, ...args));
              }
              for (const key of Object.keys(fields)) {
                assert.throws(() => verify(JSON.stringify({...fields, [key]: null}), ...args));
              }
              const wrong = ['{}', '{}', args[3], args[2], args[2], 'release', 'other',
                             'another', 'other', 2];
              wrong.forEach((value, i) => {
                assert.throws(() => verify(raw, ...args.map((v, j) => i === j ? value : v)));
              });
            }
            """,
        )
