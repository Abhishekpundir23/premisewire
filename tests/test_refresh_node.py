"""Recheck the same A-relative question in both runtimes without forwarding B or C."""

import json
import shutil
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.challenge import answer_challenge, plan_challenge, verify_challenge
from premisewire.github import capture_run
from premisewire.pilot_demo import demo_plan
from premisewire.refresh import (
    pack_refresh,
    refresh_challenge,
    refresh_seal,
    unpack_refresh,
    verify_refresh,
)

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_JS = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  encodeChallenge as encode, refreshSeal, refreshChallenge,
  packRefresh, unpackRefresh, verifyRefresh, verifyChallenge
} from './integrations/node/challenge.mjs';
const data = JSON.parse(readFileSync(0,'utf8'));
const bytes = obj => new Uint8Array(Buffer.from(encode(obj)+'\\n'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _capture(states, attempt=1, *, ids=None):
    names = ["2", "10", "𐀀", "Ｂ", *[f"测试 {i}" for i in range(12)]][: len(states)]
    jobs = []
    for i, state in enumerate(states):
        if state == "missing":
            continue
        pending = state in ("queued", "in_progress", "waiting")
        jobs.append(
            dict(
                name=names[i],
                databaseId=ids[i] if ids else 100 * attempt + i,
                status=state if pending else "completed",
                conclusion=None if pending else state,
            )
        )
    run = dict(
        databaseId=95,
        workflowDatabaseId=22,
        headSha="c" * 40,
        attempt=attempt,
        status="in_progress",
        conclusion="",
        jobs=jobs,
        url=f"https://github.com/example/demo/actions/runs/95/attempts/{attempt}",
    )
    return capture_run(run, run["headSha"], names)


def _histories():
    pairs = demo_plan()["cases"][:18]
    for x, y in zip(pairs[::2], pairs[1::2], strict=True):
        yield x["id"], x["before"], x["after"], y["after"]
    base = _capture(["queued"] * 16)
    yield "wide", base, _capture(["success"] * 15 + ["in_progress"]), _capture(["success"] * 16)
    yield "same-start", base, base, _capture(["skipped"] * 16)
    yield (
        "missing",
        _capture(["success", "success"]),
        _capture(["missing", "queued"], 2),
        _capture(["missing", "success"], 2),
    )
    yield (
        "blocker",
        _capture(["queued", "queued"]),
        _capture(["failure", "queued"]),
        _capture(["failure", "success"]),
    )
    yield (
        "waiting",
        _capture(["queued", "queued"]),
        _capture(["waiting", "queued"]),
        _capture(["queued", "success"]),
    )


def _exchange(a, b, case, claim):
    q = plan_challenge(a, b, case_id=case, claim=claim)
    return q, answer_challenge(a, b, q)


@unittest.skipUnless(_supported(), "Node.js 22+ required for refresh replay")
class RefreshNodeTest(unittest.TestCase):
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

    def test_cross_runtime_replay_matches_a_fresh_challenge(self):
        inputs = []
        for case, a, b, c in _histories():
            for claim in (
                dict(status=a["status"]),
                dict(receipt_current=True),
                dict(status=a["status"], receipt_current=True),
            ):
                q, w = _exchange(a, b, case, claim)
                direct, full = _exchange(a, c, case, claim)
                replay = verify_challenge(
                    a,
                    direct,
                    full,
                    case_id=case,
                    claim=claim,
                    expected=direct["seal"],
                    latest=c["fingerprint"],
                )
                packet = refresh_challenge(a, b, c, q)
                renewal = refresh_seal(a, b, c, case_id=case, fields=list(claim))
                result = verify_refresh(
                    a,
                    q,
                    w,
                    packet,
                    case_id=case,
                    claim=claim,
                    expected=q["seal"],
                    renewal=renewal,
                    opened=c["fingerprint"],
                    latest=c["fingerprint"],
                )
                self.assertEqual(result["exchange"], dict(request=direct, reply=full))
                for field in ("answer", "differences", "outcome"):
                    self.assertEqual(result[field], replay[field])
                inputs.append([a, b, c, q, w, packet, pack_refresh(packet).hex(), renewal, result])

        outputs = self.node(
            inputs,
            """
            const output = data.map(([a,b,c,q,w,packet,hex,renewal,result]) => {
              const {case:caseId,claim} = q;
              const expected = q.seal, opened = c.fingerprint;
              assert.equal(refreshSeal(a,b,c,caseId,Object.keys(claim).reverse()),renewal);
              if (Object.keys(claim).length===2) assert.equal(refreshSeal(a,b,c,caseId),renewal);
              const sender = refreshChallenge(a,b,c,bytes(q));
              assert.equal(encode(sender), JSON.stringify(packet));
              const unpacked = unpackRefresh(new Uint8Array(Buffer.from(hex,'hex')));
              assert.deepEqual(unpacked,packet);
              const received = verifyRefresh(a,bytes(q),encode(w),bytes(unpacked),
                {caseId,claim,expected,renewal,opened,latest:opened});
              assert.equal(encode(received),JSON.stringify(result));
              const {request,reply} = received.exchange;
              const fresh = verifyChallenge(a,encode(request),encode(reply),
                {caseId,claim,expected:request.seal,latest:opened});
              assert.deepEqual(fresh.answer,received.answer);
              return [encode(sender),packRefresh(sender).toString('hex')];
            });
            console.log(JSON.stringify(output));
        """,
        )
        for (a, _, c, q, w, packet, packed, renewal, result), (wire, hex_data) in zip(
            inputs, outputs, strict=True
        ):
            self.assertEqual(hex_data, packed)
            self.assertEqual(unpack_refresh(bytes.fromhex(hex_data)), packet)
            checked = verify_refresh(
                a,
                q,
                w,
                wire,
                case_id=q["case"],
                claim=q["claim"],
                expected=q["seal"],
                renewal=renewal,
                opened=c["fingerprint"],
                latest=c["fingerprint"],
            )
            self.assertEqual(checked, result)

    def test_end_read_is_last_and_withheld_results_publish_nothing(self):
        a, b, c = (
            _capture(["queued", "queued"]),
            _capture(["success", "queued"]),
            _capture(["success", "success"]),
        )
        q, w = _exchange(a, b, "case", dict(status="unknown", receipt_current=True))
        self.node(
            [a, b, c, q, w],
            r"""
            const [a,b,c,q,w]=data;
            const packet=refreshChallenge(a,b,c,encode(q));
            const head=c.fingerprint, old=b.fingerprint;
            const options={caseId:q.case,claim:q.claim,expected:q.seal,
              renewal:refreshSeal(a,b,c,q.case),opened:head};
            const run=(update,opts={})=>verifyRefresh(a,encode(q),encode(w),update,{...options,...opts});
            for(const opened of [null,head,old]) for(const closed of [null,head,old]) {
              let count=0;
              const got=run(encode(packet),{opened,latest:()=>{count++;return closed}});
              assert.equal(count,1);
              if(opened===head && closed===head) {
                assert.deepEqual(got.changed_fields,['status']);
                assert.deepEqual(got.reused,[1]); // "10" sorts before "2"
              } else {
                const outcome=opened===null || closed===null ? 'unavailable' : 'superseded';
                assert.deepEqual(got,{after:head,answer:null,case:q.case,changed_fields:[],
                  differences:[],exchange:null,format:'premisewire/recheck/1',outcome,
                  request:w.request,reused:[]});
              }
            }
            const text=encode(packet);
            const changed=patch=>encode({...packet,...patch});
            let reads=0;
            const latest=()=>{reads++;return null};
            for(const bad of [packet,packRefresh(packet),text+'\n\n',Buffer.from('\uFEFF'+text),
              '{"case":"other",'+text.slice(1), '{"rows":[],'+text.slice(1),Buffer.alloc(16385),
              changed({request:'a'.repeat(64)}),changed({rows:[null,null]}),
              changed({rows:[packet.rows[0],w.rows[0]]}),changed({changed:0})]) {
              assert.throws(()=>run(bad,{latest}));
            }
            for (const patch of [{opened:'bad'},{renewal:q.seal},{expected:options.renewal},
                                 {caseId:'other'},{claim:{status:'unknown'}}]) {
              assert.throws(()=>run(text,{latest,...patch}));
            }
            assert.throws(()=>verifyRefresh(a,encode(q),encode({...w,rows:[]}),text,
              {...options,opened:null,latest}));
            assert.equal(reads,0);
            assert.throws(()=>run(text,{opened:null,latest:'invalid'}));
            assert.throws(()=>run(text,{opened:undefined,latest:null}));
            assert.throws(()=>run(text,{latest:()=>undefined}));
            assert.throws(()=>run(text,{latest:()=>{throw Error('read failed')}}), /read failed/);
        """,
        )

    def test_individually_valid_proofs_must_fit_one_history(self):
        waiting = _capture(["queued", "queued"])
        prior = _capture(["success", "queued"])
        absent = _capture(["missing", "missing"])
        # Each A → B and A → C pair is valid in isolation. Simulate an
        # inconsistent observer that failed to check the B → C transition.
        bad = [
            (waiting, prior, waiting),
            (waiting, prior, prior),
            (waiting, prior, _capture(["timed_out", "queued"])),
            (waiting, _capture(["in_progress", "queued"]), _capture(["waiting", "queued"])),
            (absent, waiting, _capture(["success", "success"], ids=[101, 100])),
            (
                waiting,
                _capture(["queued", "queued"], 2),
                _capture(["success", "success"], 3, ids=[200, 201]),
            ),
            (waiting, _capture(["success", "queued"], 3), _capture(["queued", "success"], 2)),
            # A hidden row appeared after A and then disappeared in B's attempt.
            (absent, _capture(["success", "failure"], 2), _capture(["missing", "failure"], 2)),
        ]
        inputs = []
        for a, b, c in bad:
            claim = {"status": "unknown"}
            q, w = _exchange(a, b, "case", claim)
            fresh, reply = _exchange(a, c, "case", claim)
            cache = dict(zip(q["ask"], w["rows"], strict=True))
            packet = dict(
                format="premisewire/refresh/1",
                request=w["request"],
                after=c["fingerprint"],
                attempt=c["attempt"],
                changed=reply["changed"],
                ask=fresh["ask"],
                rows=[
                    None if cache.get(i) == row else row
                    for i, row in zip(fresh["ask"], reply["rows"], strict=True)
                ],
            )
            renewal = sha256(
                canonical(["premisewire/refresh-seal/1", q["seal"], fresh["seal"]]).encode()
            ).hexdigest()
            with self.assertRaises(WireError):
                verify_refresh(
                    a,
                    q,
                    w,
                    packet,
                    case_id="case",
                    claim=claim,
                    expected=q["seal"],
                    renewal=renewal,
                    opened=None,
                    latest=None,
                )
            inputs.append([a, b, c, q, w, packet, renewal])
        self.node(
            inputs,
            """
          for(const [a,b,c,q,w,p,renewal] of data) {
            assert.throws(()=>refreshSeal(a,b,c,q.case,['status']));
            assert.throws(()=>refreshChallenge(a,b,c,encode(q)));
            let calls=0;
            const options = {caseId:q.case,claim:q.claim,expected:q.seal,renewal,opened:null,
              latest:()=>{calls++;return null}};
            assert.throws(()=>verifyRefresh(a,encode(q),encode(w),encode(p),options));
            assert.equal(calls,0);
          }
        """,
        )

    def test_binary_masks_distinguish_missing_from_reuse(self):
        packet = dict(
            format="premisewire/refresh/1",
            request="35" * 32,
            after="27" * 32,
            attempt=2**53 - 1,
            changed=0x8003,
            ask=[0, 1, 15],
            rows=[None, [None, "missing", None], [2**53 - 1, "completed", "x" * 64]],
        )
        wire = pack_refresh(packet)
        self.node(
            [packet, wire.hex()],
            """
          const [packet,hex]=data;
          const wire=packRefresh(packet);
          assert.ok(Buffer.isBuffer(wire));
          assert.equal(wire.toString('hex'),hex);
          assert.deepEqual(unpackRefresh(wire),packet);
          assert.equal(wire.readUInt16BE(80),1);
          assert.equal(wire[82],0);
          assert.equal(wire[83],72);
          const put=(i,value)=>{const x=Buffer.from(wire);x[i]=value;return x};
          for(let i=0;i<wire.length;i++) assert.throws(()=>unpackRefresh(wire.subarray(0,i)));
          for(const bad of [
            hex,Buffer.alloc(16385),Buffer.concat([wire,Buffer.of(0)]),put(0,0),
            put(68,64),put(76,0),put(78,129),put(80,2),put(83,73),put(84,64),put(92,255),
            Buffer.concat([put(83,15).subarray(0,92),Buffer.from('success')]),
          ]) assert.throws(()=>unpackRefresh(bad));
          for(const patch of [
            {format:'other'},{extra:0},{attempt:0},{changed:65536},{ask:[1,0,15]},
            {ask:[0,0,15]},{ask:[0,1,16]},{rows:[]},{rows:[null,null,[1,'waiting','']]},
          ]) assert.throws(()=>packRefresh({...packet,...patch}));
        """,
        )
