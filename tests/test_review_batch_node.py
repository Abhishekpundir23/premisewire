"""Exercise the one-snapshot review queue across the JavaScript and Python hosts."""

import shutil
import subprocess
import unittest
from collections import defaultdict
from pathlib import Path

from experiments.routing.corpus import questions
from premisewire import canonical
from premisewire.observer import build_feed
from premisewire.pilot_demo import demo_plan
from premisewire.recheck import assess_reviews

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { assessReview, assessReviews } from './integrations/node/recheck.mjs';

const data = JSON.parse(readFileSync(0,'utf8'));
const wire = feed => Buffer.from(encode(feed)+'\n');
"""


def _note(feed, revision, key, select="both", baseline=1):
    samples = feed["samples"][:revision]
    case = feed["case"]
    return dict(
        id=key,
        opening=dict(
            case=case,
            revision=revision,
            fingerprint=samples[-1]["fingerprint"],
            digest=build_feed(case_id=case, samples=samples)["digest"],
        ),
        baseline=samples[baseline - 1]["fingerprint"],
        select=select,
        grant="both",
        confirmed=select,
    )


def _queue():
    rows = {row["id"]: row for row in demo_plan()["cases"]}
    a, b, c = (rows["run-08-1"]["before"], rows["run-08-1"]["after"], rows["run-08-2"]["after"])
    feed = build_feed(case_id="desk", samples=[a, b, c])
    notes = [
        _note(feed, 1, "first"),
        _note(feed, 2, "older", "receipt"),
        _note(feed, 2, "newer", "receipt", 2),
        _note(feed, 3, "latest"),
    ]
    return feed, dict(caseId="desk", expected=feed["digest"], notes=notes)


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for review queues")
class ReviewBatchNode(unittest.TestCase):
    def node(self, data, script):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(data),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_all_routing_cases_match_the_reference_and_both_single_readers(self):
        cases = defaultdict(list)
        for q in questions():
            cases[q.group].append(q)
        packets = []
        for case, rows in cases.items():
            feed = build_feed(case_id=case, samples=rows[0].samples)
            notes = []
            expected = []
            for q in rows:
                key = "n-" + q.key
                note = _note(feed, q.opening, key, q.select, q.baseline)
                notes.append(note | dict(grant=q.grant, confirmed=q.confirmed))
                expected.append(dict(id=key, **q.guidance))
            options = dict(caseId=case, expected=feed["digest"], notes=notes)
            python = assess_reviews(feed, case_id=case, expected=feed["digest"], notes=notes)
            self.assertEqual(python, expected)
            packets.append([feed, options, expected])
        self.node(
            packets,
            r"""
            for (const [feed, options, expected] of data) {
              const {notes, ...target} = options;
              const before = encode([feed, options]);
              for (const input of [feed, encode(feed), wire(feed)]) {
                assert.deepEqual(assessReviews(input, options), expected);
              }
              const singles = notes.map(({id,...note}) =>
                ({id, ...assessReview(feed,{...target,...note})}));
              assert.deepEqual(singles, expected);
              assert.equal(encode([feed, options]), before);
              assert.deepEqual(assessReviews(feed, {...options, notes:notes.toReversed()}),
                expected.toReversed());
            }
        """,
        )

    def test_no_feed_read_during_preflight_and_skipped_rows_never_consult_evidence(self):
        self.node(
            _queue(),
            r"""
            const [feed, host] = data;
            const first = host.notes[0];
            const masked = {...first, baseline:'0'.repeat(64),
              opening:{...first.opening, revision:256}};
            const held = [
              {...masked, id:'deny', grant:'status', confirmed:null},
              {...masked, id:'missing', confirmed:null},
              {...masked, id:'other', confirmed:'receipt'}
            ];
            const expected = [
              {id:'deny', action:'deny', reason:'denied', changed:[]},
              {id:'missing', action:'ask', reason:'unconfirmed', changed:[]},
              {id:'other', action:'ask', reason:'mismatch', changed:[]},
            ];
            let reads = 0;
            const blocked = {get samples() { reads++; throw Error('unexpected feed access'); }};
            const check = notes => assessReviews(blocked, {...host,notes});
            assert.deepEqual(check(held), expected);
            for (const patch of [
              {id:''}, {id:'Bad'}, {id:1}, {id:'a'.repeat(49)}, {confirmed:'missing'},
              {confirmed:undefined}, {select:'none'}, {grant:true}, {baseline:null}, {extra:true},
              {opening:{...first.opening,case:'wrong'}}, {opening:null},
              {opening:{...first.opening,revision:257}}, {opening:{...first.opening,digest:'bad'}}
            ]) assert.throws(()=>check([first,{...held[0],...patch}]));
            for (const notes of [
              null, {}, [], Array(2), [first, , held[1]], [first, null], [first, {...first}],
              Object.assign([first], {extra:true}), Array.from({length:257},(_,i)=>({...first,id:'n'+i}))
            ]) assert.throws(()=>check(notes));
            for (const patch of [{caseId:'other'}, {expected:'bad'}, {grant:'both'}, {notes:undefined}]) {
              assert.throws(()=>assessReviews(blocked,{...host,...patch}));
            }
            assert.equal(reads, 0);
            const result = assessReviews(feed,{...host,notes:[...held,first]});
            assert.deepEqual(result.slice(0,3), expected);
            assert.deepEqual(result[3].changed, ['receipt_current','status']);
        """,
        )

    def test_maximum_batch_snapshots_metadata_before_reading_once(self):
        self.node(
            _queue(),
            r"""
            const [feed, host] = data;
            const notes = Array.from({length:256},(_,i) => ({
              ...structuredClone(host.notes[i%4]), id:i ? 'n'+i : 'constructor'
            }));
            const expectedIds = notes.map(n=>n.id);
            let reads = 0;
            const input = {...feed, get samples(){
              reads++;
              notes.at(-1).opening.digest = '0'.repeat(64);
              notes[0].grant = 'none';
              notes[1].id = 'replaced';
              notes[2].baseline = notes[1].baseline;
              notes.length = 0;
              return feed.samples;
            }};
            const results = assessReviews(input, {...host,notes});
            assert.equal(reads, 1);
            assert.deepEqual(results.map(r=>r.id), expectedIds);
            const changes = [['receipt_current','status'],[],['receipt_current'],[]];
            for (const [i,row] of results.entries()) assert.deepEqual(row.changed,changes[i%4]);
            results[0].changed.length = 0;
            assert.deepEqual(results[4].changed, changes[0]);
            assert.deepEqual(assessReviews(feed,host)[0].changed, changes[0]);
        """,
        )

    def test_one_invalid_authorized_row_or_wire_rejects_the_whole_batch(self):
        feed, host = _queue()
        a, _, c = feed["samples"]
        fork = build_feed(case_id="desk", samples=[a, None, c])
        self.node(
            [feed, host, _note(fork, 3, "fork")],
            r"""
            const [feed, host, fork] = data;
            const last = host.notes.at(-1);
            const late = {...last,id:'late'};
            for (const bad of [
              fork,
              {...late,opening:{...last.opening,revision:4}},
              {...late,opening:{...last.opening,fingerprint:feed.samples[0].fingerprint}},
              {...late,baseline:'1'.repeat(64)},
              {...late,opening:host.notes[0].opening,baseline:last.opening.fingerprint}
            ]) assert.throws(()=>assessReviews(feed,{...host,notes:[...host.notes,bad]}),
                                error=>error.message.includes(bad.id));
            const forged = structuredClone(feed);
            forged.samples[1].status='supported';
            const text=encode(feed);
            for (const bad of [
              forged, ' '+text, text+'\n\n', '{"case":"desk",'+text.slice(1),
              Buffer.from([0xff]), Buffer.alloc(8*1024*1024+1)
            ]) assert.throws(()=>assessReviews(bad,host));
            assert.throws(()=>assessReviews(feed,{...host,expected:'b'.repeat(64)}));
            assert.equal(assessReviews(feed,host).length,4);
        """,
        )
