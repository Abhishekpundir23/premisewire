"""Check the first relevant review event in both directions across runtimes."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from experiments.review_updates import _scripted
from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.recheck import review_updates
from premisewire.review_cause import explain_review, verify_review_cause

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { buildRunFeed } from './integrations/node/observer.mjs';
import { reviewUpdates } from './integrations/node/recheck.mjs';
import { explainReview, verifyReviewCause } from './integrations/node/review-cause.mjs';

const data = JSON.parse(readFileSync(0,'utf8'));
const wire = value => Buffer.from(encode(value)+'\n');
const at = revision => buildRunFeed({caseId:'desk',samples:data.samples.slice(0,revision)});
const options = (feed, note) => ({caseId:'desk', expected:feed.digest, reviewer:'mira', note});
const display = (feed, note) => {
  const {version,...row} = note;
  const [result] = reviewUpdates(feed, {caseId:'desk',expected:feed.digest,notes:[row]});
  return {...note, seen:result.checkpoint};
};
"""


def _inputs():
    samples = [
        _capture(8101, "b" * 40, 84025, i, "success", outcome, "success") if outcome else None
        for i, outcome in enumerate(
            ["failure", "failure", "success", "failure", None, "failure", "success"], 1
        )
    ]
    base = samples[0]["fingerprint"]
    return dict(
        samples=samples,
        note=dict(
            id="brief",
            instance="first",
            version=1,
            opening=dict(
                case="desk",
                revision=1,
                digest=build_feed(case_id="desk", samples=samples[:1])["digest"],
                fingerprint=base,
            ),
            baseline=base,
            select="status",
            grant="both",
            confirmed="status",
            seen=None,
        ),
    )


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required to check review causes")
class ReviewCauseNode(unittest.TestCase):
    def node(self, script, data=None):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(_inputs() if data is None else data),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout else None

    def test_scripted_displays_cross_verify_in_both_directions(self):
        packets = []
        for case, samples, displays in _scripted():
            seen = {}
            for version, (revision, notes) in enumerate(displays, 1):
                feed = build_feed(case_id=case, samples=samples[:revision])
                target = dict(case_id=case, expected=feed["digest"])
                queue = [n | dict(seen=seen.get((n["id"], n["instance"]))) for n in notes]
                updates = review_updates(feed, **target, notes=queue)
                for item, update in zip(queue, updates, strict=True):
                    note = item | dict(version=version)
                    message = explain_review(feed, **target, reviewer="mira", note=note)
                    self.assertEqual(message["attention"], update["attention"])
                    packets.append([feed, note, canonical(message)])
                    seen[(note["id"], note["instance"])] = update["checkpoint"]
        replies = self.node(
            r"""
            const replies = data.map(([feed,note,python]) => {
              const host = {...options(feed,note), caseId:feed.case};
              const before = encode([feed,host]);
              const result = explainReview(feed,host);
              assert.equal(encode(result),python);
              assert.deepEqual(verifyReviewCause(python,wire(feed),host),result);
              assert.deepEqual(verifyReviewCause(wire(result),encode(feed),host),result);
              assert.equal(encode([feed,host]),before);
              return encode(result);
            });
            console.log(JSON.stringify(replies));
            """,
            packets,
        )
        for (feed, note, expected), wire in zip(packets, replies, strict=True):
            result = verify_review_cause(
                (wire + "\n").encode(),
                feed,
                case_id=feed["case"],
                expected=feed["digest"],
                reviewer="mira",
                note=note,
            )
            self.assertEqual(canonical(result), expected)

    def test_first_event_wins_even_if_a_later_gap_or_change_dominates_the_decision(self):
        self.node(
            r"""
            const read = (r, n) => explainReview(at(r),options(at(r),n));
            const status = data.note;
            const both = {...status,select:'both',confirmed:'both'};
            const receipt = {...status,select:'receipt',confirmed:'receipt'};
            const change = {kind:'change', revision:3, fields:{status:['refuted','supported']}};
            for (const end of [3,4,5,6,7]) {
              assert.deepEqual(read(end,status).cause,change);
              assert.deepEqual(read(end,both).cause,
                {kind:'change',revision:2,fields:{receipt_current:[true,false]}});
              assert.deepEqual(read(end,display(at(2),both)).cause,change);
            }
            const stale = display(at(2),receipt);
            assert.equal(read(4,stale).attention,'open');
            assert.equal(read(4,stale).cause,null);
            assert.equal(read(2,status).attention,'clear');
            assert.equal(read(2,status).cause,null);
            assert.deepEqual(read(7,stale).cause,{kind:'lost',revision:5});
            assert.deepEqual(read(7,display(at(5),status)).cause,{kind:'restored',revision:6});
            const fresh = {...both,baseline:data.samples[1].fingerprint,
              opening:{...status.opening,revision:2,digest:at(2).digest,
                fingerprint:data.samples[1].fingerprint}};
            assert.deepEqual(read(4,fresh).cause,{...change,fields:{
              ...change.fields, receipt_current:[true,false]}});
            """
        )

    def test_reject_context_swaps_even_when_both_would_produce_the_same_change(self):
        self.node(
            r"""
            const feed = at(4), note = display(at(1),data.note), host = options(feed,note);
            const result = explainReview(feed,host);
            const message = wire(result);
            for (const change of [
              {reviewer:'dev'}, {note:{...note,version:2}},
              {note:display(at(2),data.note)}, {note:data.note},
              {note:{...data.note,id:'other'}}, {note:{...data.note,instance:'replacement'}},
              {note:{...data.note,grant:'status'}}
            ]) {
              const other = {...host,...change};
              assert.deepEqual(explainReview(feed,other).cause,result.cause);
              assert.throws(()=>verifyReviewCause(message,feed,other));
            }
            assert.throws(()=>verifyReviewCause(message,at(3),options(at(3),note)));
            assert.throws(()=>verifyReviewCause(message,at(3),host));
            const fork = buildRunFeed({caseId:'desk',samples:[data.samples[0],null,data.samples[2]]});
            const stale = display(fork,data.note);
            assert.throws(()=>explainReview(feed,options(feed,stale)));
            const bad = structuredClone(feed);
            bad.samples[2].status = 'refuted';
            assert.throws(()=>verifyReviewCause(message,bad,host));
            """
        )

    def test_withheld_and_invalid_requests_never_open_evidence(self):
        self.node(
            r"""
            let reads = 0;
            const feed = at(4), prior = display(at(3),data.note);
            const blocked = {digest:feed.digest,get samples() { reads++; throw Error('read'); }};
            for (const patch of [{grant:'none'},{confirmed:null},{confirmed:'receipt'}]) {
              for (const n of [data.note,prior]) {
                const note = {...n,...patch}, host = options(feed,note);
                const packet = explainReview(blocked,host);
                assert.deepEqual(packet.cause,{kind:n.seen?'access':'withheld'});
                assert.deepEqual(verifyReviewCause(wire(packet),blocked,host),packet);
                const held = display(blocked,note);
                assert.equal(explainReview(blocked,options(feed,held)).cause,null);
                const back = {...data.note,seen:held.seen,version:2};
                assert.deepEqual(explainReview(feed,options(feed,back)).cause,{kind:'access'});
              }
            }
            const host = options(feed,prior);
            for (const patch of [{reviewer:'Bad'}, {reviewer:null}, {extra:true}, {caseId:4},
              {expected:'x'}, {note:null}, {[Symbol()]:false}]) {
              assert.throws(()=>explainReview(blocked,{...host,...patch}));
            }
            for (const patch of [{id:'Bad'}, {version:0}, {version:true}, {version:1.1},
              {version:2**53}, {instance:null}, {extra:0}, {grant:'missing'},
              {seen:{...prior.seen,tag:'0'.repeat(64)}}, {seen:{...prior.seen,[Symbol()]:0}},
              {opening:{...prior.opening,extra:true}}]) {
              assert.throws(()=>explainReview(blocked,options(feed,{...prior,...patch})));
            }
            assert.equal(reads,0);
            """
        )

    def test_compare_exact_bytes_including_field_set_and_revision(self):
        self.node(
            r"""
            const feed = at(4), host = options(feed,data.note);
            const r = explainReview(feed,host), text = encode(r);
            const check = packet => verifyReviewCause(packet,feed,host);
            assert.deepEqual(check(new Uint8Array(wire(r))),r);
            for (const packet of [
              r,null,{},text+'\n\n',text+'\r\n',' '+text,'\uFEFF'+text,Buffer.from([0xff]),
              'a'.repeat(1025),text.replace('{','{"attention":"new",'),
              text.replace('"revision":3','"revision":3.0'),JSON.stringify(r,null,2),
              wire({...r,attention:'open'}),wire({...r,cause:null}),wire({...r,extra:1}),
              wire({...r,cause:{...r.cause,revision:4}}),
              wire({...r,cause:{...r.cause,fields:{...r.cause.fields,receipt_current:[true,false]}}})
            ]) assert.throws(()=>check(packet));
            """
        )

    def test_one_feed_read_and_no_late_context_changes(self):
        self.node(
            r"""
            const feed = at(4), note = display(at(2),data.note), host = options(feed,note);
            const result = explainReview(feed,host);
            const bytes = wire(result);
            let reads = 0;
            const input = {...feed,get samples() {
              reads++;
              bytes.fill(0);
              host.reviewer='dev';
              note.grant='none';
              note.version++;
              note.seen.tag='0'.repeat(64);
              note.opening.revision=4;
              return feed.samples;
            }};
            assert.deepEqual(verifyReviewCause(bytes,input,host),result);
            assert.equal(reads,1);
            """
        )
