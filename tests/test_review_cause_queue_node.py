"""Check the same ordered cause array and independent scopes in Python and Node.js."""

import shutil
import subprocess
import unittest
from pathlib import Path

from examples.review_updates_demo import _history, _notes
from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.recheck import review_updates
from premisewire.review_cause import explain_review, explain_reviews, verify_review_causes

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_JS = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import {
  explainReview, explainReviews, verifyReviewCause, verifyReviewCauses
} from './integrations/node/review-cause.mjs';
const {feed, reviews, python} = JSON.parse(readFileSync(0,'utf8'));
const target = {caseId:feed.case, expected:feed.digest};
const host = {...target, reviews};
const bytes = rows => Buffer.from(encode(rows)+'\n');
const [mira, dev] = reviews;
"""


def _mixed():
    samples = _history()
    feed = build_feed(case_id="desk", samples=samples)
    status, receipt, both = _notes(samples)

    def entry(who, note, at=None, **changes):
        seen = None
        if at is not None:
            prior = build_feed(case_id="desk", samples=samples[:at])
            result = review_updates(
                prior, case_id="desk", expected=prior["digest"], notes=[dict(note, seen=None)]
            )
            seen = result[0]["checkpoint"]
        return dict(reviewer=who, note=dict(note, seen=seen, version=1) | changes)

    second = build_feed(case_id="desk", samples=samples[:2])
    base = samples[1]["fingerprint"]
    later = dict(
        receipt,
        opening=dict(case="desk", revision=2, digest=second["digest"], fingerprint=base),
    )
    # Different users may track the same note. Two identical changes must
    # still produce distinct contexts. A prior receipt is already obsolete.
    return feed, [
        entry("mira", status, 3),
        entry("dev", status, 3),
        entry("mira", receipt, 5),
        entry("dev", receipt, 6),
        entry("mira", both, 2, version=2, grant="none"),
        entry("dev", both, confirmed=None),
        entry("lee", later),
        entry("sol", later, baseline=base),
        entry("sam", status, 7),
    ]


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for cross-runtime cause arrays")
class CauseQueueNode(unittest.TestCase):
    def node(self, script, size=None):
        feed, reviews = _mixed()
        if size:
            reviews = [dict(reviews[0], reviewer=f"r{i}") for i in range(size)]
        opts = dict(case_id="desk", expected=feed["digest"], reviews=reviews)
        result = explain_reviews(feed, **opts)
        python = canonical(result)
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _JS + script],
            cwd=_ROOT,
            input=canonical(dict(feed=feed, reviews=reviews, python=python)),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if proc.stdout:
            self.assertEqual(proc.stdout, python + "\n")
            self.assertEqual(verify_review_causes(proc.stdout.encode(), feed, **opts), result)
        return result

    def test_independent_receipt_bases_gaps_and_grants(self):
        rows = self.node(
            r"""
            const before = encode([feed,host]);
            const result = explainReviews(feed,host);
            assert.deepEqual(result,reviews.map(item => explainReview(feed,{...target,...item})));
            for (const text of [python,python+'\n',bytes(result),new Uint8Array(bytes(result))]) {
              assert.deepEqual(verifyReviewCauses(text,bytes(feed),host),result);
            }
            result.forEach((packet,i) => {
              assert.deepEqual(verifyReviewCause(encode(packet),feed,{...target,...reviews[i]}),packet);
            });
            assert.deepEqual(explainReviews(feed,{...host,reviews:reviews.toReversed()}),
              result.toReversed());
            assert.equal(encode([feed,host]),before);
            console.log(encode(result));
            """
        )
        self.assertEqual(rows[0]["cause"], rows[1]["cause"])
        self.assertNotEqual(rows[0]["context"], rows[1]["context"])
        self.assertEqual(rows[2]["cause"], dict(kind="lost", revision=6))
        self.assertEqual(rows[3]["cause"], dict(kind="restored", revision=7))
        self.assertEqual(rows[4]["cause"], dict(kind="access"))
        self.assertEqual(rows[5]["cause"], dict(kind="withheld"))
        self.assertEqual(rows[6]["cause"], dict(kind="lost", revision=6))
        self.assertEqual(rows[7]["cause"]["fields"], {"receipt_current": [True, False]})
        self.assertEqual(rows[8]["attention"], "open")
        feed, reviews = _mixed()
        for row, item in zip(rows, reviews, strict=True):
            self.assertEqual(
                row, explain_review(feed, case_id="desk", expected=feed["digest"], **item)
            )

    def test_one_read_for_256_rows_and_no_mutable_host_references(self):
        self.node(
            r"""
            const expected = JSON.parse(python);
            const bytesIn = bytes(expected);
            let reads = 0;
            const input = {...feed,get samples() {
              reads++;
              bytesIn.fill(0);
              reviews.at(-1).note.opening.revision = 4;
              reviews.at(-1).note.seen.tag = '0'.repeat(64);
              reviews.at(-1).note.grant = 'none';
              reviews[0].reviewer = 'other';
              host.expected = 'a'.repeat(64);
              reviews.length = 0;
              return feed.samples;
            }};
            const answer = verifyReviewCauses(bytesIn,input,host);
            assert.equal(reads,1);
            assert.equal(new Set(answer.map(row=>row.context)).size,256);
            assert.deepEqual(answer,expected);
            console.log(encode(answer));
            """,
            size=256,
        )

    def test_all_withheld_skip_feed_and_mixed_rows_ignore_withheld_baselines(self):
        self.node(
            r"""
            let reads=0;
            const blocked = {get samples(){reads++;throw Error('unexpected read')}};
            const held = [{grant:'none'},{confirmed:null},{confirmed:'receipt'}].map((patch,i)=>({
              reviewer:'r'+i,
              note:{...mira.note,seen:null,...patch,baseline:'0'.repeat(64),
                opening:{...mira.note.opening,revision:256}}
            }));
            const claims = explainReviews(blocked,{...target,reviews:held});
            assert.ok(claims.every(row=>row.cause.kind==='withheld'));
            assert.deepEqual(verifyReviewCauses(bytes(claims),blocked,{...target,reviews:held}),claims);
            assert.equal(reads,0);
            const mixed = explainReviews(feed,{...target,reviews:[mira,...held]});
            assert.deepEqual(mixed.slice(1),claims);
            assert.deepEqual(mixed[0],JSON.parse(python)[0]);
            """
        )

    def test_malformed_or_duplicate_late_row_fails_before_read(self):
        self.node(
            r"""
            let reads=0;
            const blocked = {get samples(){reads++;throw Error('unexpected read')}};
            const duplicate = {...mira,note:{...mira.note,instance:'next',version:2,seen:null}};
            for (const bad of [undefined, null, {}, [], Array.from({length:257},(_,i)=>({...dev,reviewer:'r'+i})), [mira, ,dev],
              [mira,null],[mira,duplicate],[mira,{...dev,extra:0}], [mira,{...dev,reviewer:'A'}],
              [mira,{...dev,note:{...dev.note,version:2**53}}],
              [mira,{...dev,note:{...dev.note,seen:{...dev.note.seen,tag:'b'.repeat(64)}}}],
              Object.assign([mira],{[Symbol()]:true}),Object.assign([mira],{extra:null})]) {
              assert.throws(()=>explainReviews(blocked,{...target,reviews:bad}));
            }
            for (const patch of [{caseId:'A'},{expected:'unknown'},{other:true}]) {
              assert.throws(()=>explainReviews(blocked,{...host,...patch}));
            }
            for (const msg of [reviews,{},null,'é'.repeat(131073),Buffer.alloc(262145)]) {
              assert.throws(()=>verifyReviewCauses(msg,blocked,host));
            }
            assert.equal(reads,0);
            """
        )

    def test_wire_tampering_missing_or_reassigned_packet_aborts_the_queue(self):
        self.node(
            r"""
            const rows = JSON.parse(python);
            const first = rows[0], last = rows.at(-1);
            const check = text=>verifyReviewCauses(text,feed,host);
            for (const bad of [
              encode(first),encode([]),encode(rows.slice(1)),encode(rows.concat(last)),
              encode(rows.with(-1,first)),encode(rows.with(-1,{...last,attention:'new'})),
              encode(rows.with(1,first).with(0,rows[1])),encode(rows.with(1,first)),
              python+'\n\n',python+'\r\n',' '+python,python.replace('[{','[{"cause":null,'),
              python.replace('"revision":4','"revision":4.0'),Buffer.from([0xff])
            ]) assert.throws(()=>check(bad));
            const one = {...target,reviews:[mira]};
            assert.deepEqual(verifyReviewCauses(encode([first]),feed,one),[first]);
            assert.throws(()=>verifyReviewCauses(encode(first),feed,one));
            assert.throws(()=>verifyReviewCause(encode([first]),feed,{...target,...mira}));
            // An old packet is invalid even if this reviewer sees the same change.
            for(const patch of [{reviewer:'lou'},{note:{...dev.note,version:2}}]){
              const changed = {...host,reviews:reviews.with(1,{...dev,...patch})};
              assert.deepEqual(explainReviews(feed,changed)[1].cause,first.cause);
              assert.throws(()=>verifyReviewCauses(python,feed,changed));
            }
            const wrong = {...dev,note:{...dev.note,baseline:'a'.repeat(64)}};
            assert.throws(()=>explainReviews(feed,{...target,reviews:[mira,wrong]}));
            const altered = structuredClone(feed);
            altered.samples.at(-1).status='supported';
            assert.throws(()=>verifyReviewCauses(python,altered,host));
            assert.deepEqual(check(python),rows);
            """
        )
