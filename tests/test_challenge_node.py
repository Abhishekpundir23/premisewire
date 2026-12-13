"""Cross-runtime replay against pinned CI evidence, including both binary directions."""

import json
import shutil
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.challenge import (
    answer_challenge,
    challenge_seal,
    plan_challenge,
    verify_challenge,
)
from premisewire.challenge_binary import pack_challenge, unpack_challenge
from premisewire.github import capture_run
from premisewire.pilot_demo import demo_plan

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  answerChallenge, challengeSeal, encodeChallenge as encode, packChallenge as pack,
  planChallenge, unpackChallenge as unpack, verifyChallenge,
} from './integrations/node/challenge.mjs';
const data = JSON.parse(readFileSync(0, 'utf8'));
"""
_NAMES = (
    "2",
    "10",
    "A",
    "__proto__",
    "😺",
    "Ｂ",
    "𐀀",
    "Tests 🧪",
    "unit",
    "Линт",
    "构建",
    "विकास",
    "β",
    "j",
    "k",
    "l",
)


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


def _capture(default, **overrides):
    jobs = []
    for i, name in enumerate(_NAMES):
        state = overrides.get(name, default)
        jobs.append(
            dict(
                databaseId=2**53 - 1 - i,
                name=name,
                status="queued" if state == "queued" else "completed",
                conclusion=None if state == "queued" else state,
            )
        )
    run = dict(
        databaseId=71,
        workflowDatabaseId=20,
        attempt=1,
        headSha="b" * 40,
        status="in_progress",
        conclusion="",
        jobs=jobs,
        url="https://github.com/example/paintbox/actions/runs/71/attempts/1",
    )
    return capture_run(run, run["headSha"], list(_NAMES))


def _pairs():
    for case in demo_plan()["cases"][:18]:
        yield case["id"], case["before"], case["after"]
    waiting = _capture("queued")
    yield "replay", waiting, waiting
    yield "full-mask", waiting, _capture("success")
    yield "numeric", waiting, _capture("success", **{"2": "failure", "10": "timed_out"})
    yield "astral", waiting, _capture("success", **{"Ｂ": "failure", "𐀀": "timed_out"})
    yield "pending", waiting, _capture("skipped")
    yield "existing", _capture("queued", A="failure"), _capture("success", A="failure")


def _hash(value):
    return sha256(canonical(value).encode()).hexdigest()


@unittest.skipUnless(_supported(), "Node.js 22+ required for challenge replay")
class ChallengeNodeTest(unittest.TestCase):
    def node(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            input=canonical(data),
            encoding="utf-8",
            cwd=_ROOT,
            timeout=30,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_both_directions_across_scopes_and_freshness_states(self):
        inputs = []
        for case, before, after in _pairs():
            for claim in (
                {"status": "supported"},
                {"receipt_current": True},
                {"status": "refuted", "receipt_current": False},
            ):
                request = plan_challenge(before, after, case_id=case, claim=claim)
                reply = answer_challenge(before, after, canonical(request))
                seal = challenge_seal(before, after, case_id=case, fields=list(claim))
                expected = [
                    verify_challenge(
                        before,
                        request,
                        reply,
                        case_id=case,
                        claim=claim,
                        expected=seal,
                        latest=latest,
                    )
                    for latest in (after["fingerprint"], "0" * 64, None)
                ]
                inputs.append(
                    [
                        before,
                        after,
                        request,
                        reply,
                        expected,
                        seal,
                        pack_challenge(request).hex(),
                        pack_challenge(reply).hex(),
                    ]
                )
        outputs = self.node(
            inputs,
            r"""
            const result = data.map(([a,b,q,w,answers,expected,packedQ,packedW]) => {
              const {case: caseId, claim} = q;
              const request = planChallenge(a,b,caseId,claim);
              const seal = challengeSeal(a,b,caseId,Object.keys(claim).reverse());
              assert.equal(seal,expected);
              if (Object.keys(claim).length===2) assert.equal(challengeSeal(a,b,caseId),seal);
              assert.equal(encode(request),JSON.stringify(q));
              const reply = answerChallenge(a,b,new Uint8Array(Buffer.from(JSON.stringify(q)+'\n')));
              assert.equal(encode(reply),JSON.stringify(w));
              const fromQ = unpack(Buffer.from(packedQ,'hex'));
              const fromW = unpack(new Uint8Array(Buffer.from(packedW,'hex')));
              assert.deepEqual(fromQ,request);
              assert.deepEqual(fromW,reply);
              [b.fingerprint,'0'.repeat(64),null].forEach((latest,i) => {
                const options = {caseId,claim,expected,latest};
                assert.deepEqual(verifyChallenge(a,JSON.stringify(q),Buffer.from(JSON.stringify(w)+'\n'),
                  options),answers[i]);
                assert.deepEqual(verifyChallenge(a,encode(fromQ),encode(fromW),options),answers[i]);
              });
              return [encode(request),encode(reply),pack(request).toString('hex'),pack(reply).toString('hex')];
            });
            console.log(JSON.stringify(result));
        """,
        )
        for (a, b, q, w, answers, seal, packed_q, packed_w), (req, reply, raw_q, raw_w) in zip(
            inputs, outputs, strict=True
        ):
            self.assertEqual((raw_q, raw_w), (packed_q, packed_w))
            self.assertEqual(answer_challenge(a, b, req.encode()), w)
            for request, witness in (
                (req, reply),
                (unpack_challenge(bytes.fromhex(raw_q)), unpack_challenge(bytes.fromhex(raw_w))),
            ):
                self.assertEqual(
                    verify_challenge(
                        a,
                        request,
                        witness,
                        case_id=q["case"],
                        claim=q["claim"],
                        expected=seal,
                        latest=b["fingerprint"],
                    ),
                    answers[0],
                )

    def test_canonical_wire_and_trust_boundaries(self):
        self.node(
            [_capture("queued"), _capture("success")],
            r"""
            const [a,b] = data, caseId = 'case-1', claim = {status:'unknown',receipt_current:true};
            const q = planChallenge(a,b,caseId,claim), request = encode(q);
            const w = answerChallenge(a,b,request), reply = encode(w);
            const options = {caseId,claim,expected:q.seal,latest:null};
            const verify = (question,answer,patch={}) =>
              verifyChallenge(a,question,answer,{...options,...patch});
            const invalid = (object,raw) => [
              object, null, 'null', ' '+raw, raw+'\n\n', raw+'\r\n', Buffer.from('\uFEFF'+raw),
              Buffer.from([255]), Buffer.alloc(16385), '{"format":"duplicate",'+raw.slice(1),
              JSON.stringify(Object.fromEntries(Object.entries(object).reverse())),
              encode({...object,extra:0})
            ];
            for (const input of invalid(q,request)) {
              assert.throws(() => answerChallenge(a,b,input));
              assert.throws(() => verify(input,reply));
            }
            for (const input of invalid(w,reply)) assert.throws(() => verify(request,input));
            for (const patch of [{caseId:'other'},{expected:'0'.repeat(64)},{latest:undefined},
                {latest:'bad'}, {claim:{...claim,receipt_current:false}}]) {
              assert.throws(() => verify(request,reply,patch));
            }
            for (const latest of [b.fingerprint,'1'.repeat(64),null]) {
              for (const patch of [{request:'a'.repeat(64)},{attempt:2},{rows:[]},{changed:0}]) {
                assert.throws(() => verify(request,encode({...w,...patch}),{latest}));
              }
            }
            for (const fields of [[],['other'],['status','status'],'status']) {
              assert.throws(() => challengeSeal(a,b,caseId,fields));
            }
            for (const bad of [{},{status:'bad'},{receipt_current:1},{...claim,other:null}]) {
              assert.throws(() => planChallenge(a,b,caseId,bad));
            }
            assert.throws(() => planChallenge(a,b,'Uppercase',claim));
            assert.throws(() => planChallenge(b,a,caseId,claim));
            assert.throws(() => planChallenge({...a,sha:'0'.repeat(40)},b,caseId,claim));
            assert.throws(() => verifyChallenge({...a,status:'supported'},request,reply,options));
        """,
        )

    def test_matching_hashes_do_not_excuse_insufficient_or_redundant_evidence(self):
        a, b = _capture("queued"), _capture("success", **{"10": "failure"})
        opts = dict(case_id="proof", claim={"status": "supported"})
        q = plan_challenge(a, b, **opts)
        self.assertEqual(q["ask"], [0])
        base = answer_challenge(a, b, q)
        jobs = [[j["id"], j["status"], j["conclusion"]] for j in b["jobs"].values()]
        cases = []
        for ask in ([], [1], [0, 1], [0, 0], [1, 0]):
            rows = [jobs[i] for i in ask]
            seal = _hash(
                [
                    "premisewire/challenge-seal/1",
                    "proof",
                    a["fingerprint"],
                    _hash(a["receipt"]),
                    b["fingerprint"],
                    1,
                    base["changed"],
                    ["status"],
                    ask,
                    rows,
                ]
            )
            request = q | dict(ask=ask, seal=seal)
            reply = base | dict(request=_hash(request), rows=rows)
            with self.assertRaises(WireError):
                verify_challenge(a, request, reply, **opts, expected=seal, latest=None)
            cases.append([request, reply])
        self.node(
            [a, b, cases],
            """
            const [a,b,cases] = data;
            for (const [q,w] of cases) {
              assert.throws(() => answerChallenge(a,b,encode(q)));
              assert.throws(() => verifyChallenge(a,encode(q),encode(w),
                {caseId:q.case,claim:q.claim,expected:q.seal,latest:null}));
            }
        """,
        )

    def test_all_binary_flags_tags_and_other_conclusion_lengths(self):
        records = []
        for flag in range(1, 12):
            claim = {}
            if flag & 3:
                claim["status"] = (None, "supported", "refuted", "unknown")[flag & 3]
            if flag & 12:
                claim["receipt_current"] = bool(flag & 4)
            records.append(
                dict(
                    format="premisewire/challenge/1",
                    seal="54" * 32,
                    case="a" * 48,
                    claim=claim,
                    ask=[0, 2, 15],
                )
            )
        rows = [[None, "missing", None]]
        for state in ("requested", "pending", "waiting", "queued", "in_progress"):
            rows.append([len(rows), state, None])
        for outcome in ("success", "failure", "timed_out", *("x" * n for n in range(1, 65))):
            rows.append([len(rows), "completed", outcome])
        for i in range(0, len(rows), 16):
            records.append(
                dict(
                    format="premisewire/witness/1",
                    request="a3" * 32,
                    after="91" * 32,
                    changed=65535,
                    attempt=2**53 - 1,
                    rows=rows[i : i + 16],
                )
            )
        output = self.node(
            [[r, pack_challenge(r).hex()] for r in records],
            """
            console.log(JSON.stringify(data.map(([record,hex]) => {
              assert.deepEqual(unpack(Buffer.from(hex,'hex')),record);
              const bytes = pack(record);
              assert.ok(Buffer.isBuffer(bytes));
              return bytes.toString('hex');
            })));
        """,
        )
        for record, raw in zip(records, output, strict=True):
            self.assertEqual(bytes.fromhex(raw), pack_challenge(record))
            self.assertEqual(unpack_challenge(bytes.fromhex(raw)), record)

    def test_binary_rejects_invalid_lengths_flags_counts_tags_and_aliases(self):
        self.node(
            [_capture("queued"), _capture("success")],
            """
          const [a,b] = data;
          const q = planChallenge(a,b,'case',{receipt_current:true});
          const w = answerChallenge(a,b,encode(q));
          const req = pack(q), rep = pack(w);
          assert.equal(w.rows.length,1);
          const put = (buf,i,v) => {const copy=Buffer.from(buf); copy[i]=v; return copy;};
          const longer = Buffer.concat([put(rep,79,15),Buffer.from('success')]);
          for (const invalid of [
              req.toString('hex'), Buffer.alloc(16385), req.subarray(0,39), rep.subarray(0,-1),
              put(req,0,0), put(req,38,0), put(req,38,12), put(req,38,17), put(req,39,225),
              put(rep,68,64), put(rep,78,17), put(rep,79,73), put(rep,80,64),
              Buffer.from(rep).fill(0,76,78), Buffer.from(rep).fill(0,80,88),
              Buffer.concat([rep,Buffer.of(0)]), longer, put(longer,88,255),
          ]) assert.throws(() => unpack(invalid));
          for (const invalid of [
              {...q,ask:[1,0]}, {...q,ask:[1,1]}, {...q,ask:[16]}, {...q,claim:{}},
              {...w,rows:[[1,'queued','']]}, {...w,extra:true}, {...w,attempt:2**53},
              {...w,changed:0}, {...w,rows:[[null,'missing','success']]},
          ]) assert.throws(() => pack(invalid));
        """,
        )
