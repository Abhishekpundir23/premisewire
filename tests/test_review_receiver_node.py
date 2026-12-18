"""A receiver may reopen the same desk with either implementation."""

import shutil
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.protocol import decode
from premisewire.review_exchange import ReviewExchange, verify_exchange_receipt
from premisewire.review_outbox import ReviewOutbox
from premisewire.review_refs import review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_ROUTE = dict(sender="build", recipient="desk", task="check:77")
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
_JS = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { acceptReview, readReview, reviewReceipt, withdrawReview }
  from './integrations/node/review-receiver.mjs';
import { confirmReview, offerReview, withdrawReviewOffer } from './integrations/node/review-exchange.mjs';
import { confirmDisplay } from './integrations/node/review-desk.mjs';

const {host,source,slots,offer,request,extra}=JSON.parse(readFileSync(0, 'utf8'));
const {caseId,reviewer,database,sender,recipient,task}=host;
const slim={caseId,reviewer,database,sender,recipient,task};
const denied = { message: 'Review unavailable. Ask the host to refresh the review.' };
const wire=value=>Buffer.from(JSON.stringify(value));
const notice=withdrawReviewOffer(offer,'a2a');
const expected={format:'premisewire/review-received/1', id:notice.id};
const confirm=probe=>wire(confirmReview(request,probe,slots,source));
const accept=(check=confirm)=>acceptReview(request,wire(offer),slots,host,check,'a2a');
const read=(check=confirm)=>readReview(request,slots,host,check);
const emit=value=>console.log(JSON.stringify(value));
"""


def _supported():
    return (
        _NODE
        and subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
        == 0
    )


def _host(host):
    return {"caseId" if k == "case_id" else k: str(v) for k, v in (host | _ROUTE).items()}


@unittest.skipUnless(_supported(), "requires node:sqlite")
class ReviewReceiverNode(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.a, self.notes = _write_case(self.root / "sender", "mira")
        self.b, self.others = _write_case(self.root / "reader #4 ? %", "mira")
        self.request = "review-7"
        self.left, self.right = [
            dict(slots=_SLOTS, **{k: host[k] for k in ("expected", "feed", "pending", "packets")})
            for host in (self.a, self.b)
        ]
        self.source, self.target = [
            ReviewExchange(host["database"], case_id="reviewtool", reviewer="mira", **_ROUTE)
            for host in (self.a, self.b)
        ]
        self.queue = ReviewOutbox(self.a["database"], sender="build")
        self.offer = self.queue.issue(
            self.request,
            recipient="desk",
            task="check:77",
            case_id="reviewtool",
            reviewer="mira",
            encoding="a2a",
            **self.left,
        )
        self.values = review_values(_SLOTS, **self.b)

    def node(self, script, extra=None):
        inputs = dict(
            request=self.request,
            host=_host(self.b),
            source=_host(self.a),
            offer=self.offer,
            slots=_SLOTS,
            extra=extra,
        )
        proc = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", _JS + script],
            cwd=_ROOT,
            input=canonical(inputs).encode(),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(proc.stderr)
        return decode(proc.stdout) if proc.stdout else None

    def confirm(self, probe):
        return self.source.confirm(self.request, probe, **self.left)

    def test_node_issues_receipt_python_can_read_and_retire(self):
        receipt = self.node(
            """
          const received=await accept(async p=>confirm(p));
          assert.deepEqual(received, expected);
          assert.deepEqual(await read(), extra);
          emit(received);
        """,
            self.values,
        )
        self.assertTrue(verify_exchange_receipt(self.offer, receipt, encoding="a2a"))
        self.assertEqual(self.target.receipt(self.request), receipt)
        self.assertEqual(
            self.target.read(self.request, confirm=self.confirm, **self.right), self.values
        )
        _change("revoke", self.a, self.notes)
        (job,) = self.queue.pending()
        ack = self.target.withdraw(self.request, job["notice"])
        for host in (self.a, self.b):
            for key in ("packets", "pending", "feed"):
                host[key].unlink()
        self.assertEqual(
            self.node("""
          let calls=0;
          const no=()=>{calls++;throw Error('unexpected probe')};
          assert.deepEqual(reviewReceipt(request,slim),expected);
          assert.deepEqual(await acceptReview(request,offer,[],slim,no,'a2a'),expected);
          await assert.rejects(read(no),denied);
          assert.equal(calls,0);
          emit(withdrawReview(request,wire(notice),slim));
        """),
            ack,
        )
        self.assertTrue(self.queue.acknowledge(job["sequence"], ack, recipient="desk"))

    def test_python_arrival_node_rechecks_and_withdraws(self):
        receipt = self.target.accept(
            self.request, self.offer, confirm=self.confirm, encoding="a2a", **self.right
        )
        ack = self.node(
            """
          assert.deepEqual(reviewReceipt(request,host),expected);
          assert.deepEqual(await read(),extra);
          const ack=withdrawReview(request,JSON.stringify(notice),slim);
          assert.deepEqual(ack,withdrawReview(request,notice,host));
          emit(ack);
        """,
            self.values,
        )
        self.assertTrue(
            self.source.verify_withdrawal(self.request, self.offer, ack, encoding="a2a")
        )
        self.assertEqual(self.target.receipt(self.request), receipt)
        with self.assertRaises(WireError):
            self.target.read(self.request, confirm=self.confirm, **self.right)

    def test_exact_withdrawal_scope_and_no_unintended_desk(self):
        self.node(
            """
          const wrong={...slim,task:'other'};
          const alternate=withdrawReview(request,notice,wrong);
          assert.notEqual(alternate.id,notice.id);
          await accept();
          assert.deepEqual(await read(),extra);
          assert.throws(()=>reviewReceipt(request,wrong),denied);
          await assert.rejects(acceptReview(request,offer,slots,wrong,confirm,'a2a'),denied);
          await assert.rejects(readReview(request,slots,{...host,reviewer:'jo'},confirm),denied);
          const reply=withdrawReview(request,notice,slim);
          assert.notEqual(reply.id,alternate.id);
          await assert.rejects(read(),denied);
          assert.deepEqual(await accept(),expected);
        """,
            self.values,
        )

    def test_every_probe_is_fresh_even_after_rejection(self):
        self.node(
            """
          const used=new Set();
          let replay;
          function fresh(p){
            assert.equal(used.has(p.nonce),false);
            used.add(p.nonce);
            return confirmReview(request,p,slots,source);
          }
          await accept(p=>(replay=fresh(p)));
          const bad=[
            (p,r)=>replay,
            (p,r)=>({...r,id:'0'.repeat(64)}),
            (p,r)=>({...r,review:'0'.repeat(64)}),
            (p,r)=>({...r,extra:false}),
            (p,r)=>({...r,format:notice.format}),
            (p,r)=>Object.defineProperty(r,'nonce',{get(){return p.nonce}}),
            (p,r)=>JSON.stringify(r).padEnd(4097),
            (p,r)=>'{"nonce":"bad",'+JSON.stringify(r).slice(1),
            (p,r)=>Buffer.from([255]),
            (p,r)=>Promise.reject(Error('private source detail')),
            (p,r)=>{p.nonce='0'.repeat(64);return confirm(p)},
          ];
          for(const corrupt of bad) await assert.rejects(read(p=>corrupt(p,fresh(p))),denied);
          assert.deepEqual(await read(async p=>JSON.stringify(fresh(p)).padEnd(4096)),extra);
          assert.equal(used.size,bad.length+2);
        """,
            self.values,
        )

    def test_no_partial_arrival_or_false_ack_for_malformed_messages(self):
        self.node("""
          let calls=0;
          const check=p=>{calls++;return confirm(p)};
          const raw=JSON.stringify(offer);
          const bad=[raw.padEnd(4097), {...offer,extra:null}, {...offer,parts:[...offer.parts,...offer.parts]},
            raw.replace('"parts":','"parts":[],"parts":'), {...offer,artifactId:'0'.repeat(64)},
            {...offer,parts:[{...offer.parts[0],data:notice}]}, Buffer.from([255])];
          for(const packet of bad){
            await assert.rejects(acceptReview(request,packet,slots,host,check,'a2a'),denied);
          }
          await assert.rejects(acceptReview(request,offer,slots,host,check),denied);
          for(const packet of [offer,expected,{...notice,extra:null},{...notice,id:'0'.repeat(65)},
              '{"id":"bad",'+JSON.stringify(notice).slice(1),wire(notice).subarray(1)]){
            assert.throws(()=>withdrawReview(request,packet,host),denied);
          }
          assert.equal(calls,0);
          assert.throws(()=>reviewReceipt(request,slim),denied);
          await assert.rejects(accept(()=>Promise.reject(Error('offline'))),denied);
          assert.throws(()=>reviewReceipt(request,host),denied);
          assert.deepEqual(await accept(check),expected);
          assert.equal(calls,1);
        """)

    def test_mutation_of_callers_desk_does_not_redirect_a_pending_read(self):
        self.node(
            """
          await accept();
          const original={...host};
          const selected=structuredClone(slots);
          const values=await read(async probe=>{
            const reply=confirm(probe);
            host.task='other';
            host.database=source.database;
            host.reviewer='jo';
            slots.reverse();
            await Promise.resolve();
            return reply;
          });
          assert.deepEqual(values,extra);
          const confirmOriginal=p=>confirmReview(request,p,selected,source);
          const another={...original};
          await assert.rejects(readReview(request,selected,another,async probe=>{
            const reply=confirmOriginal(probe);
            another.database=source.database;
            another.task='elsewhere';
            withdrawReview(request,notice,slim);
            return reply;
          }),denied);
          assert.deepEqual(reviewReceipt(request,slim),expected);
        """,
            self.values,
        )

    def test_unselected_ticket_rechecked_in_arrival_and_read_transaction(self):
        for op in ("accept", "read"):
            with self.subTest(op=op), TemporaryDirectory() as directory:
                self.b, self.others = _write_case(Path(directory), "mira")
                self.node(
                    """
                  const tickets=JSON.parse(readFileSync(host.pending));
                  const {id,ticket}=tickets.find(t=>t.id==='handoff');
                  assert(!slots.some(slot=>slot.id===id));
                  const change=async probe=>{
                    const reply=confirm(probe);
                    confirmDisplay(database,{caseId,reviewer,shown:[{id,ticket}]});
                    return reply;
                  };
                  if(extra==='accept'){
                    await assert.rejects(accept(change),denied);
                    assert.throws(()=>reviewReceipt(request,slim),denied);
                  } else {
                    await accept();
                    await assert.rejects(read(change),denied);
                    assert.deepEqual(reviewReceipt(request,slim),expected);
                  }
                """,
                    op,
                )

    def test_concurrent_success_recovers_only_the_matching_request(self):
        self.node(
            """
          await assert.rejects(acceptReview(request,offer,slots.toReversed(),host,confirm,'a2a'),denied);
          const won=await accept(async ()=>{
            assert.deepEqual(await accept(),expected);
            throw Error('sender offline');
          });
          assert.deepEqual(won,expected);
          const other=offerReview(request,slots.toReversed(),source);
          await assert.rejects(acceptReview(request,other,slots,host,confirm),denied);
          await assert.rejects(readReview(request,slots.toReversed(),host,confirm),denied);
          assert.deepEqual(await read(),extra);
        """,
            self.values,
        )

    def test_damaged_arrival_cannot_be_treated_as_missing(self):
        self.node("await accept();")
        with closing(sqlite3.connect(self.b["database"])) as db, db:
            db.execute("UPDATE review_exchanges SET binding=binding||char(0)||'garbage'")
        self.node("""
          let calls=0;
          const no=()=>{calls++;throw Error('private detail')};
          assert.throws(()=>reviewReceipt(request,slim),denied);
          await assert.rejects(accept(no),denied);
          await assert.rejects(read(no),denied);
          assert.equal(calls,0);
        """)

    def test_missing_or_unmanaged_database_does_not_gain_tables(self):
        absent = self.root / "not created.db"
        wrong = self.root / "irrelevant.db"
        with closing(sqlite3.connect(wrong)) as db, db:
            db.execute("CREATE TABLE sample(n INTEGER PRIMARY KEY)")
        before = wrong.read_bytes()
        self.node(
            """
          for(const database of [...extra,':memory:','-']){
            const endpoint={...slim,database};
            assert.throws(()=>withdrawReview(request,notice,endpoint),denied);
            assert.throws(()=>reviewReceipt(request,endpoint),denied);
            await assert.rejects(acceptReview(request,offer,slots,{...host,database},confirm,'a2a'),denied);
          }
        """,
            [str(absent), str(wrong)],
        )
        self.assertFalse(absent.exists())
        self.assertEqual(wrong.read_bytes(), before)
