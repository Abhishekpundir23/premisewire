"""Check host-controlled field selection and projection in Python and Node.js."""

import json
import shutil
import subprocess
import unittest
from hashlib import sha256
from itertools import product
from pathlib import Path

from premisewire import canonical
from premisewire.pilot_demo import demo_plan
from premisewire.scope import resolve_scope, scope_request

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_JS = """
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { resolveScope, scopeRequest } from './integrations/node/scope.mjs';
const data = JSON.parse(readFileSync(0,'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for scope replay")
class ScopeNodeTest(unittest.TestCase):
    def node(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _JS + script],
            input=canonical(data),
            encoding="utf-8",
            cwd=_ROOT,
            timeout=30,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_every_pilot_pair_selection_grant_and_freshness_state(self):
        cases = demo_plan()["cases"][:18]
        selections = ("status", "receipt", "both", "clarify")
        grants = ("none", "status", "receipt", "both")
        inputs = []
        for case in cases:
            a, b = case["before"], case["after"]
            wires = [
                canonical(scope_request(case["id"], a["fingerprint"], select))
                for select in selections
            ]
            inputs.append([case["id"], a, b, wires])
        outputs = self.node(
            [inputs, selections, grants],
            r"""
            const [cases,selections,grants] = data;
            const results = [];
            for (const [caseId,a,b,wires] of cases) {
              const baseline = a.fingerprint;
              for (const [index,select] of selections.entries()) {
                const wire = encode(scopeRequest(caseId,baseline,select));
                assert.equal(wire,wires[index]);
                for (const grant of grants) for (const head of [b.fingerprint,a.fingerprint,null]) {
                  const calls = [];
                  const answer = resolveScope(new Uint8Array(Buffer.from(wire+'\n')),{
                    caseId,baseline,grant,
                    load() { calls.push('load'); return [a,b]; },
                    latest() { calls.push('latest'); return head; }
                  });
                  const allowed = select!=='clarify' && (grant===select || grant==='both');
                  assert.deepEqual(calls,allowed ? ['load','latest'] : []);
                  if (answer.answer) {
                    const keys = select==='both' ? ['receipt_current','status'] :
                      [select==='receipt' ? 'receipt_current' : 'status'];
                    assert.deepEqual(Object.keys(answer.answer),keys);
                  }
                  results.push([wire,encode(answer)]);
                }
              }
            }
            console.log(JSON.stringify(results));
            """,
        )
        expected = []
        for key, a, b, wires in inputs:
            for wire, grant, head in product(
                wires, grants, [b["fingerprint"], a["fingerprint"], None]
            ):
                answer = resolve_scope(
                    wire,
                    case_id=key,
                    baseline=a["fingerprint"],
                    grant=grant,
                    load=lambda a=a, b=b: (a, b),
                    latest=lambda head=head: head,
                )
                self.assertEqual(answer["request"], sha256(wire.encode()).hexdigest())
                expected.append([wire, canonical(answer)])
        self.assertEqual(len(outputs), 18 * 4 * 4 * 3)
        self.assertEqual(outputs, expected)

    def test_rejects_noncanonical_messages_before_callbacks(self):
        self.node(
            demo_plan()["cases"][0],
            r"""
            const {id:caseId,before:a,after:b} = data;
            const baseline = a.fingerprint;
            const q = scopeRequest(caseId,baseline,'status');
            const wire = encode(q);
            let calls = 0;
            const options = {caseId,baseline,grant:'both',
              load() { calls++; return [a,b]; },latest() { calls++; return b.fingerprint; }};
            for (const input of [q, null, ['status'], new String(wire), new ArrayBuffer(5),
              'null','{}','[]','forbidden',wire+' ',wire+'\n\n',wire+'\r\n',' '+wire,
              '\uFEFF'+wire, Buffer.from('\uFEFF'+wire),Buffer.from([0xc0,0x80]),
              Buffer.alloc(1025),'é'.repeat(513),wire.replace('status','st\\u0061tus'),
              JSON.stringify(q),'{"select":"status",'+wire.slice(1),
              '{"case":"other",'+wire.slice(1),encode({...q,format:'premisewire/scope/2'}),
              encode({...q,grant:'both'}),encode({...q,select:['status']}),encode({...q,case:null}),
              encode({...q,baseline:'a'.repeat(64)}),encode({...q,case:'elsewhere'})]) {
              assert.throws(()=>resolveScope(input,options));
            }
            assert.equal(calls,0);
            const expected = resolveScope(wire,options);
            for (const input of [wire+'\n',Buffer.from(wire),new Uint8Array(Buffer.from(wire))]) {
              assert.deepEqual(resolveScope(input,options),expected);
            }
            assert.equal(calls,8);
            """,
        )

    def test_invalid_constructors_or_host_context_cannot_be_silently_denied(self):
        self.node(
            demo_plan()["cases"][0],
            r"""
            const {id:caseId,before:a} = data;
            const baseline = a.fingerprint;
            assert.equal(scopeRequest('a'+'0'.repeat(47),baseline,'both').case.length,48);
            for (const bad of ['', 'A', '-a', 'x'.repeat(49), 'a\n', 'a/b', ['x'],new String('a')]) {
              assert.throws(()=>scopeRequest(bad,baseline,'both'));
            }
            for (const bad of [null,0,'A'.repeat(64),'0'.repeat(63),'0'.repeat(65),baseline+'\n']) {
              assert.throws(()=>scopeRequest(caseId,bad,'both'));
            }
            for (const bad of [null,undefined,'none','STATUS','receipt_current','__proto__',['status']]) {
              assert.throws(()=>scopeRequest(caseId,baseline,bad));
            }
            let calls = 0;
            const options = {caseId,baseline,grant:'none',load:()=>calls++,latest:()=>calls++};
            for (const choice of ['clarify','both']) {
              const q = encode(scopeRequest(caseId,baseline,choice));
              for (const grant of [null,undefined,true,'clarify','inherited','both\n',['both']]) {
                assert.throws(()=>resolveScope(q,{...options,grant}));
              }
              for (const patch of [{caseId:'other'},{baseline:'0'.repeat(64)},{load:null},
                {latest:undefined},{load:async()=>[]},{latest:function*(){}}]) {
                assert.throws(()=>resolveScope(q,{...options,...patch}));
              }
            }
            assert.equal(calls,0);
            """,
        )

    def test_verifies_captures_and_their_order_before_reading_latest(self):
        self.node(
            demo_plan()["cases"][1:3],
            """
            const [{id:caseId,before:a,after:b},other] = data;
            const baseline = a.fingerprint;
            const wire = encode(scopeRequest(caseId,baseline,'receipt'));
            let reads = 0;
            const options = {caseId,baseline,grant:'both',latest:()=>{reads++;return null;}};
            const forged = structuredClone(b);
            delete forged.fingerprint;
            forged.receipt.status = 'refuted';
            forged.fingerprint = createHash('sha256').update(encode(forged)).digest('hex');
            for (const pair of [null,{},[a],[a,b,b],Promise.resolve([a,b]),[other.before,b],
              [a,other.after],[a,forged],[a,{...b,status:'invalid'}],[a,null]]) {
              assert.throws(()=>resolveScope(wire,{...options,load:()=>pair}));
            }
            const reverse = encode(scopeRequest(caseId,b.fingerprint,'receipt'));
            assert.throws(()=>resolveScope(reverse,{...options,baseline:b.fingerprint,load:()=>[b,a]}));
            assert.throws(()=>resolveScope(wire,{...options,load:()=>{throw Error('load failed')}}),
              /load failed/);
            assert.equal(reads,0);
            """,
        )

    def test_current_read_is_last_unavailable_is_explicit_and_results_are_bounded(self):
        self.node(
            demo_plan()["cases"][0],
            """
            const {id:caseId,before:a,after:b} = data;
            const baseline = a.fingerprint;
            const wire = encode(scopeRequest(caseId,baseline,'both'));
            const run = latest=>resolveScope(wire,{caseId,baseline,grant:'both',load:()=>[a,b],latest});
            for (const bad of [undefined,false,0,'a'.repeat(63),'A'.repeat(64),[b.fingerprint],
              b.fingerprint+'\\n',Promise.resolve(null)]) {
              assert.throws(()=>run(()=>bad));
            }
            assert.throws(()=>run(()=>{throw Error('read failed')}), /read failed/);
            const current = b.fingerprint;
            const priorStatus = b.status;
            const result = run(()=>{
              b.status = b.jobs;
              b.fingerprint = baseline;
              return current;
            });
            assert.deepEqual(result,{format:'premisewire/scope-result/1',case:caseId,
              request:createHash('sha256').update(wire).digest('hex'),
              outcome:'answered',answer:{receipt_current:false,status:priorStatus}});
            """,
        )
