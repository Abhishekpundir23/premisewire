"""Offline guidance in Node and Python must agree without disclosing any answers."""

import json
import shutil
import subprocess
import unittest
from itertools import product
from pathlib import Path

from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.recheck import assess_review

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_START = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { assessReview } from './integrations/node/recheck.mjs';

const data = JSON.parse(readFileSync(0, 'utf8'));
const wire = feed => new Uint8Array(Buffer.from(encode(feed) + '\n'));
const result = (action, reason, changed = []) => ({action, reason, changed});
"""
_CASES = {row["id"]: row for row in demo_plan()["cases"]}


def _series(group):
    a = _CASES[f"run-{group:02d}-1"]
    b = _CASES[f"run-{group:02d}-2"]
    return [a["before"], a["after"], b["after"]]


def _feed(history):
    return build_feed(case_id="release", samples=history)


def _options(feed, revision=1, select="both"):
    samples = feed["samples"][:revision]
    opening = dict(
        case="release",
        revision=revision,
        fingerprint=samples[-1]["fingerprint"],
        digest=_feed(samples)["digest"],
    )
    return dict(
        caseId="release",
        expected=feed["digest"],
        opening=opening,
        baseline=samples[0]["fingerprint"],
        select=select,
        grant="both",
        confirmed=select,
    )


def _python(feed, host):
    options = dict(host)
    options["case_id"] = options.pop("caseId")
    return assess_review(feed, **options)


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for review comparison")
class RecheckNode(unittest.TestCase):
    def node(self, data, script):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(data),
            encoding="utf-8",
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout else None

    def test_interoperable_for_every_available_opening_and_selection(self):
        histories = [_series(group) for group in range(1, 10)]
        a, b, c = _series(8)
        histories.extend(([a, None, a, b, None, c], [a, b, None, c, None]))
        packets = []
        expected = []
        for history in histories:
            for end in range(1, len(history) + 1):
                feed = _feed(history[:end])
                options = []
                for revision, sample in enumerate(feed["samples"], 1):
                    if sample is None:
                        continue
                    for select in ("status", "receipt", "both"):
                        host = _options(feed, revision, select)
                        options.append(host)
                        expected.append(_python(feed, host))
                packets.append([feed, options])
        rows = self.node(
            packets,
            """
            const rows = [];
            for (const [feed, options] of data) {
              for (const host of options) {
                const response = assessReview(wire(feed), host);
                assert.deepEqual(Object.keys(response).sort(), ['action', 'changed', 'reason']);
                rows.push(response);
              }
            }
            console.log(JSON.stringify(rows));
            """,
        )
        self.assertEqual(rows, expected)

    def test_reverted_pass_and_obsolete_receipt_have_different_windows(self):
        feed = _feed(_series(8))
        self.node(
            [feed, _options(feed), _options(feed, 2)],
            """
            const [feed, first, second] = data;
            const status = {...first, select:'status', confirmed:'status', grant:'status'};
            const receipt = {...second, select:'receipt', confirmed:'receipt', grant:'receipt'};
            for (const form of [feed, wire(feed), encode(feed)]) {
              assert.deepEqual(assessReview(form, first),
                result('ask', 'changed', ['receipt_current','status']));
              // The failed attempt matters even though the latest pass matches the opening.
              assert.deepEqual(assessReview(form, status), result('ask', 'changed', ['status']));
              assert.deepEqual(assessReview(form, second), result('ask', 'changed', ['status']));
              assert.deepEqual(assessReview(form, receipt), result('retain', 'unchanged'));
              assert.deepEqual(assessReview(form, {...receipt, baseline:second.opening.fingerprint}),
                result('ask', 'changed', ['receipt_current']));
              assert.throws(() => assessReview(form, {...receipt, baseline:feed.samples[2].fingerprint}));
              assert.throws(() => assessReview(form, {...receipt, baseline:'a'.repeat(64)}));
            }
            """,
        )

    def test_all_host_permissions_and_independent_confirmations(self):
        feed = _feed(_series(2))
        fields = ("status", "receipt", "both")
        hosts = [
            _options(feed, select=select) | dict(grant=grant, confirmed=confirmed)
            for select, grant, confirmed in product(fields, (*fields, "none"), (*fields, None))
        ]
        actual = self.node(
            [feed, hosts],
            """
            const [feed, hosts] = data;
            console.log(JSON.stringify(hosts.map(host => assessReview(feed, host))));
            """,
        )
        self.assertEqual(actual, [_python(feed, host) for host in hosts])

    def test_host_rules_run_before_inspecting_any_evidence(self):
        self.node(
            _options(_feed(_series(2))),
            """
            let reads = 0;
            const feed = {get samples() { reads++; throw Error('unexpected load'); }};
            const check = patch => assessReview(feed, {...data,...patch});
            assert.deepEqual(check({grant:'status'}), result('deny', 'denied'));
            assert.deepEqual(check({grant:'none', confirmed:null}), result('deny', 'denied'));
            assert.deepEqual(check({confirmed:null}), result('ask', 'unconfirmed'));
            assert.deepEqual(check({confirmed:'receipt'}), result('ask', 'mismatch'));
            const opening = data.opening;
            for (const patch of [
              {caseId:'other'}, {expected:null}, {baseline:false}, {caseId:'X'}, {expected:'x'.repeat(64)},
              {grant:'clarify'}, {confirmed:undefined}, {confirmed:'clarify'},
              {select:'none'}, {grant:null}, {extra:true},
            ]) assert.throws(() => check({grant:'none',...patch}));
            for (const change of [
              {revision:0}, {revision:257}, {revision:true}, {revision:1.2},
              {fingerprint:null}, {digest:'a'}, {outcome:'advanced'}, {case:'other'},
            ]) assert.throws(() => check({grant:'none',opening:{...opening,...change}}));
            const {confirmed, ...incomplete} = data;
            assert.throws(() => assessReview(feed, incomplete));
            assert.equal(reads, 0);
            """,
        )

    def test_reject_bad_wire_and_matching_tip_from_another_history(self):
        a, b, c = _series(8)
        feed = _feed([a, b, c])
        fork = _feed([a, None, c])
        self.node(
            [
                feed,
                _options(feed),
                _options(fork, 3)["opening"],
                _options(_feed([a, b, c, None, c]), 5)["opening"],
            ],
            r"""
            const [feed, host, fork, ahead] = data;
            const raw = encode(feed);
            const altered = structuredClone(feed);
            altered.samples[1].receipt.facts = {};
            for (const bad of [
              raw+'\r\n', raw+'\n\n', ' '+raw, '{"case":"release",'+raw.slice(1),
              Buffer.from([0xff]), Buffer.alloc(8*1024*1024+1), '\ufeff'+raw,
              altered, {...feed,extra:1}, {...feed,samples:[...feed.samples,null]},
            ]) assert.throws(() => assessReview(bad,host));
            for (const options of [
              {expected:'a'.repeat(64)}, {opening:fork}, {opening:ahead},
              {opening:{...host.opening,fingerprint:feed.samples[2].fingerprint}},
              {opening:{...host.opening,digest:feed.digest}},
            ]) assert.throws(() => assessReview(feed,{...host,...options}));
            """,
        )
