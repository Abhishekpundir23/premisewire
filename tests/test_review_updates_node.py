"""Display checkpoints interoperate between Node.js and Python for each note."""

import json
import shutil
import subprocess
import unittest
from collections import defaultdict
from pathlib import Path

from experiments.routing.corpus import questions
from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import _capture
from premisewire.recheck import review_updates

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = r"""
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { buildRunFeed } from './integrations/node/observer.mjs';
import { assessReviews, reviewUpdates } from './integrations/node/recheck.mjs';

const data = JSON.parse(readFileSync(0,'utf8'));
const wire = feed => Buffer.from(encode(feed)+'\n');
const host = (feed,notes) => ({caseId:feed.case, expected:feed.digest, notes});
const check = (feed,notes) => reviewUpdates(feed, host(feed,notes));
const display = (feed,note) => ({...note, seen:check(feed,[note])[0].checkpoint});
const at = revision => buildRunFeed({caseId:'desk',samples:data.samples.slice(0,revision)});
"""


def _queue():
    samples = [
        _capture(71451, "a" * 40, 10231, i, "success", outcome, "success") if outcome else None
        for i, outcome in enumerate(
            ["success", "failure", "failure", "success", "failure", None, "failure", "success"], 1
        )
    ]
    first = samples[0]["fingerprint"]
    opening = dict(
        case="desk",
        revision=1,
        digest=build_feed(case_id="desk", samples=samples[:1])["digest"],
        fingerprint=first,
    )
    return dict(
        samples=samples,
        note=dict(
            id="qa",
            instance="first",
            opening=opening,
            baseline=first,
            select="status",
            grant="status",
            confirmed="status",
            seen=None,
        ),
    )


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for display checkpoints")
class ReviewUpdatesNode(unittest.TestCase):
    def node(self, script, data=None):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(_queue() if data is None else data),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout else None

    def test_all_routing_prefixes_share_checkpoints_and_preserve_the_batch(self):
        groups = defaultdict(list)
        for question in questions():
            groups[question.group].append(question)
        packets = []
        for case, rows in groups.items():
            samples = rows[0].samples
            prior = {}
            for revision in range(1, len(samples) + 1):
                feed = build_feed(case_id=case, samples=samples[:revision])
                notes = []
                for q in rows:
                    if q.opening > revision:
                        continue
                    key = "note-" + q.key
                    start = build_feed(case_id=case, samples=samples[: q.opening])
                    notes.append(
                        dict(
                            id=key,
                            instance="first",
                            opening=dict(
                                case=case,
                                revision=q.opening,
                                digest=start["digest"],
                                fingerprint=samples[q.opening - 1]["fingerprint"],
                            ),
                            baseline=samples[q.baseline - 1]["fingerprint"],
                            select=q.select,
                            grant=q.grant,
                            confirmed=q.confirmed,
                            seen=prior.get(key),
                        )
                    )
                if not notes:
                    continue
                expected = review_updates(feed, case_id=case, expected=feed["digest"], notes=notes)
                prior = {row["id"]: row["checkpoint"] for row in expected}
                packets.append([feed, notes, expected])
        self.node(
            r"""
            for (const [feed, notes, expected] of data) {
              const before = encode([feed, notes]);
              for (const packet of [feed, wire(feed), encode(feed)]) {
                assert.deepEqual(reviewUpdates(packet, host(feed,notes)), expected);
              }
              const base = notes.map(({instance,seen,...note}) => note);
              const decisions = expected.map(({attention,checkpoint,...row}) => row);
              assert.deepEqual(assessReviews(feed,host(feed,base)), decisions);
              assert.deepEqual(check(feed, notes.toReversed()), expected.toReversed());
              assert.equal(encode([feed,notes]),before);
            }
            """,
            packets,
        )

    def test_new_flag_survives_restoration_and_skipped_gaps(self):
        self.node(
            r"""
            const status = data.note;
            const receipt = {...status, id:'audit', select:'receipt', grant:'both', confirmed:'receipt'};
            const views = [status, receipt].map(note => display(at(2), note));
            for (const [revision, attention, reason] of [
              [2,['open','open'],'changed'], [3,['open','open'],'changed'],
              [4,['new','open'],'changed'], [5,['new','open'],'changed'],
              [6,['new','new'],'unavailable'], [7,['new','new'],'interrupted']
            ]) {
              const result = check(at(revision), views);
              assert.deepEqual(result.map(r=>r.attention), attention);
              assert.ok(result.every(r=>r.reason===reason));
            }
            const outage = display(at(6),status);
            assert.equal(check(at(6),[outage])[0].attention, 'open');
            assert.equal(check(at(7),[outage])[0].attention, 'new');
            const recovered = views.map(note => display(at(7),note));
            const rows = check(at(8), recovered);
            assert.deepEqual(rows.map(r=>r.attention), ['new','open']);
            assert.ok(rows.every(r=>r.reason==='interrupted' && !r.changed.length));
            """,
        )

    def test_held_rows_carry_no_history_and_changes_of_access_resurface(self):
        self.node(
            r"""
            const feed = at(2);
            let reads = 0;
            const blocked = {get samples() { reads++; throw Error('read'); }};
            let note = display(feed, data.note);
            for (const [patch, reason, attention] of [
              [{grant:'none'},'denied','new'], [{},'denied','open'],
              [{confirmed:null},'denied','new'], [{grant:'status'},'unconfirmed','new'],
              [{confirmed:'both'},'mismatch','new'], [{},'mismatch','open']
            ]) {
              Object.assign(note,patch);
              const [r] = reviewUpdates(blocked,host(feed,[note]));
              assert.deepEqual([r.reason,r.attention,r.changed], [reason,attention,[]]);
              assert.deepEqual([r.checkpoint.revision,r.checkpoint.digest], [null,null]);
              note.seen = r.checkpoint;
            }
            assert.equal(reads, 0);
            const ready = {...note, confirmed:'status'};
            const [row] = check(feed,[ready]);
            assert.equal(row.attention,'new');
            assert.equal(check(feed,[{...ready,grant:'both',seen:row.checkpoint}])[0].attention,'new');
            assert.equal(check(at(1),[{...note,seen:null,confirmed:'status'}])[0].attention,'clear');
            """,
        )

    def test_bad_metadata_fails_before_reading_even_with_a_valid_first_row(self):
        self.node(
            r"""
            const feed = at(2), prior = display(feed,data.note), seen = prior.seen;
            let reads = 0;
            const blocked = {get samples() { reads++; throw Error('read'); }};
            const valid = {...data.note,id:'first'};
            const reject = notes => assert.throws(()=>reviewUpdates(blocked,host(feed,notes)));
            for (const patch of [
              {id:'new'}, {instance:'next'}, {instance:42}, {instance:'x'.repeat(49)},
              {select:'both'}, {baseline:'0'.repeat(64)}, {seen:undefined}, {seen:{}},
              {opening:{...prior.opening,digest:'a'.repeat(64)}}, {extra:0},
              {seen:{...seen,grant:'both'}}, {seen:{...seen,confirmed:null}},
              {seen:{...seen,tag:'b'.repeat(64)}}, {seen:{...seen,[Symbol()]:1}}
            ]) reject([valid,{...prior,...patch}]);
            // Validly encoded tags cannot turn a withheld display into a verified prefix.
            for (const patch of [
              {grant:'none'}, {confirmed:null}, {grant:'bad'}, {confirmed:'bad'},
              {revision:0}, {revision:257}, {revision:true}, {revision:null,digest:null}
            ]) {
              const changed = {...seen,...patch};
              const {grant,confirmed,revision,digest} = changed;
              changed.tag=createHash('sha256').update(encode(['premisewire/review-display/1',
                prior.id, prior.instance, prior.opening, prior.baseline, prior.select,
                grant, confirmed, revision, digest])).digest('hex');
              reject([valid,{...prior,seen:changed}]);
            }
            reject([prior, {...prior,instance:'next',seen:null}]);
            reject([prior, , valid]);
            reject([]);
            reject(Array.from({length:257}, (_,i)=>({...data.note,id:'n'+i})));
            assert.equal(reads,0);
            """,
        )

    def test_fork_and_old_target_fail_even_if_the_grant_changed(self):
        self.node(
            r"""
            const feed = at(3);
            const other = buildRunFeed({caseId:'desk',samples:[data.samples[0],null,data.samples[2]]});
            const prior = display(other,data.note);
            const valid = {...data.note,id:'first'};
            for (const grant of ['status','both']) {
              for (const target of [at(2),feed,at(4)]) {
                assert.throws(()=>check(target,[valid,{...prior,grant}]),/qa/);
              }
            }
            const rows = check(feed,[valid,{...prior,grant:'none'}]);
            assert.equal(rows[1].reason,'denied');
            assert.equal(rows[1].checkpoint.digest,null);
            """,
        )

    def test_full_queue_snapshots_past_and_present_before_reading_once(self):
        self.node(
            r"""
            const feed = at(3);
            const first = Array.from({length:256}, (_,i) => ({...data.note,id:'n'+i}));
            const seen = check(at(2),first);
            const notes = first.map((n,i)=>({...structuredClone(n),seen:seen[i].checkpoint}));
            let reads = 0;
            const input = {...feed,get samples() {
              reads++;
              notes[0].seen.digest = 'a'.repeat(64);
              notes[1].grant='none';
              notes[2].instance='other';
              notes[3].opening.revision=3;
              notes[4].seen.grant='none';
              notes.length = 0;
              return feed.samples;
            }};
            const results = reviewUpdates(input,host(feed,notes));
            assert.equal(reads,1);
            assert.equal(results.length,256);
            assert.equal(new Set(results.map(r=>r.checkpoint.tag)).size,256);
            assert.ok(results.every(r=>r.attention==='open'));
            assert.deepEqual(results.map(r=>r.checkpoint), check(feed,first).map(r=>r.checkpoint));
            """,
        )
