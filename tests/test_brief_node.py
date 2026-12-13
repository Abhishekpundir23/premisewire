"""Compare the Node presentation with checked Python claims and frozen histories."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.temporal.cases import cases
from premisewire import (
    ReplyInbox,
    canonical,
    capture_network,
    issue_reply,
    present_acceptance,
    trace_network,
)

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_RUNNER = """
    import assert from 'node:assert/strict';
    import { readFileSync } from 'node:fs';
    import { presentAcceptance } from './integrations/node/brief.mjs';
    const data = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _material(case):
    before, reviewed, accepted, latest = (
        case[k] for k in ("before", "reviewed", "accepted", "latest")
    )
    key, node, absent = case["key"], case["node"], case["unavailable"]
    review = dict(before=before, reviewed=reviewed, node=node, request=key)
    with TemporaryDirectory() as folder:
        box = ReplyInbox(Path(folder) / "authority")
        head = box.publish(reviewed, expected_revision=0)
        box.register(**review, authority="source", archive="desk")
        saved = box.publish(accepted, expected_revision=head["revision"])
        record = box.deliver(issue_reply(**review), request=key)["acceptance"]
        args = [
            canonical(record),
            canonical(trace_network(before, reviewed)),
            canonical(trace_network(before, accepted)),
            capture_network(before)["fingerprint"],
            head["snapshot"],
            saved["snapshot"],
            node,
            key,
            "source",
            "desk",
            saved["revision"],
        ]
        if latest is None:
            args.extend([None, None, None])
        else:
            previous = saved
            if case["restored"]:
                previous = box.publish(
                    accepted, expected_revision=saved["revision"], unavailable=[node]
                )
            now = box.publish(latest, expected_revision=previous["revision"], unavailable=absent)
            args.extend(
                [
                    canonical(trace_network(before, latest, unavailable=absent)),
                    now["snapshot"],
                    now["revision"],
                ]
            )
        trusted = dict(
            **review,
            accepted=accepted,
            authority="source",
            destination="desk",
            revision=saved["revision"],
            latest=latest,
            latest_revision=args[-1],
            latest_unavailable=absent,
        )
        return args, trusted


@unittest.skipUnless(_supported(), "Node.js 22+ required for brief verification")
class BriefNodeTest(unittest.TestCase):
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

    def test_frozen_history_claims_and_all_explanations_match_python(self):
        rows = []
        for case in cases():
            args, trusted = _material(case)
            report = present_acceptance(args[0], **trusted)
            self.assertEqual(report["claim"]["decision"], case["current"])
            self.assertEqual(report["assessment"]["at_acceptance"]["decision"], case["historical"])
            rows.append([args, report])
        self.assertEqual(len({r["explanation"] for _, r in rows}), 7)
        self.check(
            rows,
            r"""
            for (const [args, expected] of data) {
              assert.equal(JSON.stringify(presentAcceptance(...args)), JSON.stringify(expected));
              const bytes = args.map((v, i) => [0, 1, 2, 11].includes(i) && v !== null
                ? new Uint8Array(Buffer.from(v + '\n')) : v);
              const claim = Buffer.from(JSON.stringify(expected.claim) + '\n');
              const matched = presentAcceptance(...bytes, claim);
              assert.deepEqual(matched, {...expected, comparison: {differences: [], outcome: 'matched'}});
              const wrongTime = JSON.stringify({...expected.claim, time: 'at_acceptance'});
              assert.deepEqual(presentAcceptance(...args, wrongTime), {
                ...expected, comparison: {differences: ['time'], outcome: 'mismatch'}
              });
            }
            """,
        )

    def test_restoration_new_revision_outage_and_wrong_target(self):
        args, _ = _material(next(c for c in cases() if c["restored"]))
        self.check(
            args,
            r"""
            const fresh = presentAcceptance(...data);
            const past = presentAcceptance(...data.slice(0, 13), data[10]);
            assert.equal(past.assessment.now.snapshot, fresh.assessment.now.snapshot);
            assert.equal(past.claim.decision, fresh.claim.decision);
            assert.notEqual(past.claim.citation, fresh.claim.citation);
            const retry = presentAcceptance(...data, JSON.stringify(past.claim));
            assert.deepEqual(retry, {...fresh,
              comparison: {outcome:'mismatch', differences:['citation','revision']}});
            const offline = presentAcceptance(...data.slice(0, 11), null, null, null,
              JSON.stringify(fresh.claim));
            assert.deepEqual(offline.assessment.at_acceptance, fresh.assessment.at_acceptance);
            assert.equal(offline.claim.decision, 'wait');
            assert.equal(offline.claim.revision, null);
            assert.deepEqual(offline.comparison.differences, ['citation','decision','revision']);
            const changed = JSON.stringify({...fresh.claim, request:'other', node:'new',
              time:'at_acceptance', decision:'abstain', revision:null, citation:'0'.repeat(64)});
            assert.deepEqual(presentAcceptance(...data, changed), {...fresh, comparison: {
              outcome:'mismatch', differences:['citation','decision','node','request','revision','time']
            }});
            """,
        )

    def test_invalid_proposals_never_hide_trusted_errors_or_change_the_brief(self):
        args, _ = _material(next(c for c in cases() if c["latest"] is not None))
        self.check(
            args,
            r"""
            const expected = presentAcceptance(...data, null);
            const claim = expected.claim, raw = JSON.stringify(claim);
            const invalid = {...expected, comparison: {outcome:'invalid', differences:[]}};
            const {citation, ...incomplete} = claim;
            const reversed = JSON.stringify(Object.fromEntries(Object.entries(claim).reverse()));
            for (const input of [
              claim, '', 'null', '[1]', ' ' + raw, raw + '\n\n', raw + '\r\n', reversed,
              '{"time":"now",' + raw.slice(1), Buffer.from([0xff]), Buffer.from('\uFEFF' + raw),
              Buffer.alloc(513), JSON.stringify(incomplete), JSON.stringify({...claim, extra:'hidden'}),
              ...[ {request:'R'}, {node:'n'.repeat(49)}, {format:'other'}, {time:'then'},
                   {revision:0}, {revision:true}, {revision:2 ** 53}, {revision:1.5},
                   {citation:'A'.repeat(64)}, {decision:'unverified'} ]
                .map(patch => JSON.stringify({...claim, ...patch}))
            ]) {
              assert.deepEqual(presentAcceptance(...data, input), invalid);
            }
            const replace = (i, value) => data.map((v, j) => i === j ? value : v);
            for (const changed of [replace(0, '{}'), replace(8, 'different'), replace(9, 'elsewhere'),
                                   replace(12, '0'.repeat(64)), replace(13, 0)]) {
              assert.throws(() => presentAcceptance(...changed, 'malformed'));
            }
            assert.throws(() => presentAcceptance('{}', ...data.slice(1, 11), null, null, null, '{}'));
            """,
        )
