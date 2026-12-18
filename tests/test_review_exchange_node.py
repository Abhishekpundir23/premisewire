"""A Node producer confirms an offer against its own desk for a Python recipient."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_exchange import ReviewExchange, withdraw_exchange_offer
from premisewire.review_refs import review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_ROUTE = dict(sender="builds", recipient="release", task="Review:7.2")
_REQUEST = "report-7"
_SLOTS = [dict(id="audit", field="receipt_current"), dict(id="brief", field="status")]
_JS = """
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { offerReview, confirmReview, verifyReviewReceipt, withdrawReviewOffer, verifyReviewWithdrawal }
  from './integrations/node/review-exchange.mjs';
const { host, request, slots, extra } = JSON.parse(fs.readFileSync(0, 'utf8'));
const denied = { message:'Review unavailable. Ask the host to refresh the review.' };
const offer = encoding => offerReview(request, slots, host, encoding);
const confirm = probe => confirmReview(request, probe, slots, host);
"""


def _exchange(host):
    route = {k: host[k] for k in ("database", "case_id", "reviewer")}
    inputs = {k: host[k] for k in ("feed", "pending", "packets", "expected")}
    return ReviewExchange(**route, **_ROUTE), dict(slots=_SLOTS, **inputs)


def _supported():
    return (
        _NODE
        and not subprocess.run(
            [_NODE, "--input-type=module", "-e", "import 'node:sqlite'"],
            capture_output=True,
            timeout=10,
        ).returncode
    )


@unittest.skipUnless(_supported(), "requires node:sqlite")
class ExchangeNode(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.source, self.notes = _write_case(root / "sender #1 ? %", "mira")
        self.destination, _ = _write_case(root / "recipient", "mira")

    def node(self, script, *, extra=None, host=None):
        local = (host or self.source) | _ROUTE
        config = {"caseId" if k == "case_id" else k: str(v) for k, v in local.items()}
        proc = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", _JS + script],
            cwd=_ROOT,
            text=True,
            input=canonical(dict(host=config, request=_REQUEST, slots=_SLOTS, extra=extra)),
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(proc.stderr)
        if proc.stdout:
            return json.loads(proc.stdout)

    def test_producer_confirmations_on_an_independent_desk(self):
        before = self.source["database"].read_bytes()
        source, inputs = _exchange(self.source)
        receiver, required = _exchange(self.destination)
        self.assertNotEqual(
            self.source["pending"].read_bytes(), self.destination["pending"].read_bytes()
        )
        msg, artifact = self.node("console.log(JSON.stringify([offer(), offer('a2a')]));")
        self.assertEqual(msg, source.offer(_REQUEST, **inputs))
        self.assertEqual(artifact, source.offer(_REQUEST, encoding="a2a", **inputs))
        nonces = []

        def confirm(probe):
            nonces.append(probe["nonce"])
            response = self.node(
                "console.log(JSON.stringify(confirm(Buffer.from(JSON.stringify(extra)))));",
                extra=probe,
            )
            self.assertEqual(response, source.confirm(_REQUEST, probe, **inputs))
            return json.dumps(response, indent=2).encode()

        receipt = receiver.accept(
            _REQUEST,
            json.dumps(artifact, indent=2).encode(),
            encoding="a2a",
            confirm=confirm,
            **required,
        )
        cells = receiver.read(_REQUEST, confirm=confirm, **required)
        self.assertEqual(cells, review_values(_SLOTS, **self.destination))
        self.assertIs(cells[0]["after"], False)
        self.assertEqual(len(set(nonces)), 2)
        self.assertEqual(self.source["database"].read_bytes(), before)
        # A different envelope for the same offer still denotes one arrival.
        _change("revoke", self.source, self.notes)
        self.assertEqual(receiver.accept(_REQUEST, msg, confirm=confirm, **required), receipt)
        self.assertEqual(len(nonces), 2)
        self.node(
            """
            assert.throws(() => offer(), denied);
            assert.throws(() => confirm({format:'premisewire/review-probe/1',
              id:extra.msg.id, nonce:'3'.repeat(64)}), denied);
            assert.equal(verifyReviewReceipt(extra.msg, extra.receipt), true);
            assert.equal(verifyReviewReceipt(extra.artifact, extra.receipt, 'a2a'), true);
            """,
            extra=dict(msg=msg, artifact=artifact, receipt=receipt),
        )
        with self.assertRaises(WireError):
            receiver.read(
                _REQUEST, confirm=lambda p: source.confirm(_REQUEST, p, **inputs), **required
            )
        self.assertEqual(receiver.receipt(_REQUEST), receipt)

    def test_withdraw_original_offer_before_or_after_arrival(self):
        source, inputs = _exchange(self.source)
        receiver, required = _exchange(self.destination)
        msg = self.node("console.log(JSON.stringify(offer('a2a')));")
        early = source.offer("early", **inputs)
        receipt = receiver.accept(
            _REQUEST,
            msg,
            encoding="a2a",
            confirm=lambda p: source.confirm(_REQUEST, p, **inputs),
            **required,
        )
        _change("publish", self.source, self.notes)
        notices = self.node(
            """
            assert.throws(() => offer(), denied);
            const original = Buffer.from(JSON.stringify(extra.msg));
            const late = withdrawReviewOffer(original, 'a2a');
            assert.deepEqual(late, withdrawReviewOffer(extra.msg.parts[0].data));
            assert.throws(() => verifyReviewReceipt(extra.msg, late, 'a2a'), denied);
            console.log(JSON.stringify([withdrawReviewOffer(extra.early), late]));
            """,
            extra=dict(early=early, msg=msg),
        )
        self.assertEqual(
            notices, [withdraw_exchange_offer(early), withdraw_exchange_offer(msg, encoding="a2a")]
        )
        replies = {}
        for request, notice in zip(("early", _REQUEST), notices, strict=True):
            ack = receiver.withdraw(request, canonical(notice).encode())
            self.assertEqual(ack["format"], "premisewire/review-withdrawn/1")
            self.assertNotEqual(ack["id"], notice["id"])
            replies[request] = ack
            self.assertEqual(receiver.withdraw(request, notice), ack)
        self.node(
            """
            assert.throws(() => offer(), denied);
            assert.equal(verifyReviewWithdrawal('early', extra.early, extra.first, host), true);
            const {sender, recipient, task, caseId, reviewer} = host;
            const route = {sender, recipient, task, caseId, reviewer};
            const ack = Buffer.from(JSON.stringify(extra.late));
            assert.equal(verifyReviewWithdrawal(request, extra.msg, ack, route, 'a2a'), true);
            assert.throws(() => verifyReviewReceipt(extra.msg, ack, 'a2a'), denied);
            """,
            extra=dict(early=early, msg=msg, first=replies["early"], late=replies[_REQUEST]),
        )
        self.assertEqual(receiver.receipt(_REQUEST), receipt)
        with self.assertRaises(WireError):
            receiver.receipt("early")
        with self.assertRaises(WireError):
            receiver.read(_REQUEST, confirm=self.fail, **required)
        with self.assertRaises(WireError):
            receiver.accept("early", early, confirm=self.fail, **required)

    def test_withdrawal_acknowledgement_requires_the_intended_route_and_request(self):
        source, inputs = _exchange(self.source)
        receiver, _ = _exchange(self.destination)
        msg = source.offer(_REQUEST, **inputs)
        notice = withdraw_exchange_offer(msg)
        task = ReviewExchange(
            self.destination["database"],
            case_id="reviewtool",
            reviewer="mira",
            **dict(_ROUTE, task="other"),
        )
        wrong_task = task.withdraw(_REQUEST, notice)
        wrong_request = receiver.withdraw("other", notice)
        ack = receiver.withdraw(_REQUEST, notice)
        self.node(
            r"""
            const {msg, ack, wrongTask, wrongRequest} = extra;
            const verify = (reply, local = host) => verifyReviewWithdrawal(request, msg, reply, local);
            assert.equal(verify(JSON.stringify(ack).padEnd(4096)), true);
            assert.equal(verify(wrongTask, {...host, task:'other'}), true);
            assert.equal(verifyReviewWithdrawal('other', msg, wrongRequest, host), true);
            for (const bad of [wrongTask, wrongRequest, {...ack, id:msg.id},
                {...ack, format:'premisewire/review-received/1'}, {...ack, more:true},
                JSON.stringify(ack).padEnd(4097),
                JSON.stringify(ack).replace('{','{"\\u0069d":"' + ack.id + '",')]) {
              assert.throws(() => verify(bad), denied);
            }
            for (const patch of [{recipient:'other'}, {sender:'other'}, {task:'other'},
                {caseId:'other'}, {reviewer:'other'}, {reviewer:['mira']}, {more:true}]) {
              assert.throws(() => verify(ack, {...host, ...patch}), denied);
            }
            assert.throws(() => verifyReviewWithdrawal('other', msg, ack, host), denied);
            assert.throws(() => verifyReviewWithdrawal(request, {...msg, id:'f'.repeat(64)}, ack, host), denied);
            assert.throws(() => verifyReviewWithdrawal(request, msg, ack, host, 'a2a'), denied);
            """,
            extra=dict(msg=msg, ack=ack, wrongTask=wrong_task, wrongRequest=wrong_request),
        )

    def test_private_ticket_binds_the_source_only(self):
        code = """
          const {id} = offer();
          const probe = {id, nonce:'2'.repeat(64), format:'premisewire/review-probe/1'};
          if (extra) assert.throws(() => confirm(extra), denied);
          console.log(JSON.stringify([probe, confirm(probe)]));
        """
        first, a = self.node(code)
        second, b = self.node(code, host=self.destination, extra=first)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(a["review"], b["review"])

    def test_private_route_selection_and_task_cannot_change(self):
        self.node("""
            const { id } = offer();
            const probe = {format:'premisewire/review-probe/1', nonce:'d'.repeat(64), id};
            for (const patch of [{sender:host.recipient}, {recipient:host.sender},
                {sender:'Bad'}, {recipient:['name']}, {task:'a'.repeat(129)}, {task:' x '},
                {task:''}, {task:['x']}, {reviewer:'jo'}, {expected:'0'.repeat(64)},
                {database:host.database + '.missing'}, {slots}, {[Symbol('x')]:true}]) {
              assert.throws(() => offerReview(request, slots, {...host, ...patch}), denied);
            }
            for (const patch of [{task:'other'}, {sender:'other'}, {recipient:'other'}]) {
              const changed = {...host, ...patch};
              assert.notEqual(offerReview(request, slots, changed).id, id);
              assert.throws(() => confirmReview(request, probe, slots, changed), denied);
            }
            assert.throws(() => offer('A2A'), denied);
            assert.throws(() => offerReview('bad request', slots, host), denied);
            assert.throws(() => confirmReview('other', probe, slots, host), denied);
            assert.throws(() => confirmReview(request, probe, slots.toReversed(), host), denied);
            assert.throws(() => confirmReview(request, probe, [slots[0]], host), denied);
        """)

    def test_exact_wire_shapes_duplicates_and_byte_limits(self):
        self.node(r"""
            const message = offer(), artifact = offer('a2a'), {id} = message;
            const probe = {id, nonce:'3'.repeat(64), format:'premisewire/review-probe/1'};
            const ack = {id, format:'premisewire/review-received/1'};
            const pretty = JSON.stringify(probe, null, 2).replace('"id"', '"\\u0069d"');
            const duplicate = text => text.replace('{', '{"\\u0069d":"' + id + '",');
            assert.deepEqual(confirm(new TextEncoder().encode(pretty)), confirm(probe));
            assert.deepEqual(confirm(pretty.padEnd(4096)), confirm(probe));
            for (const bad of [null, [probe], {...probe, recipient:'other'}, {...probe, nonce:['3']},
                {...probe, nonce:'C'.repeat(64)}, {...probe, id:'1'.repeat(64)}, {id},
                {...probe, [Symbol('extra')]:true}, {...probe, format:ack.format},
                duplicate(JSON.stringify(probe)), pretty.padEnd(4097),
                Buffer.from([0xff]), Buffer.from('\ufeff' + pretty)]) {
              assert.throws(() => confirm(bad), denied);
            }
            const verify = (a, b, c) => verifyReviewReceipt(a, b, c);
            assert.equal(verify(JSON.stringify(message), JSON.stringify(ack)), true);
            assert.equal(verify(Buffer.from(JSON.stringify(artifact, null, 1)), ack, 'a2a'), true);
            for (const bad of [probe, message, {...ack, id:'0'.repeat(64)}, {...ack, more:false},
                duplicate(JSON.stringify(ack)), JSON.stringify(ack).padEnd(4097)]) {
              assert.throws(() => verify(message, bad), denied);
            }
            const [part] = artifact.parts;
            for (const bad of [message, {...artifact, artifactId:'0'.repeat(64)},
                {...artifact, parts:[part, part]}, {...artifact, metadata:{}},
                {...artifact, parts:[{...part, text:''}]}, {...artifact, parts:[{data:message}]},
                {...artifact, parts:[{...part, data:{...message, slots}}]},
                JSON.stringify(artifact).replace('"data":{', '"data":{"id":"' + id + '",')]) {
              assert.throws(() => verify(bad, ack, 'a2a'), denied);
              assert.throws(() => withdrawReviewOffer(bad, 'a2a'), denied);
            }
            assert.throws(() => withdrawReviewOffer(ack), denied);
            assert.throws(() => withdrawReviewOffer(duplicate(JSON.stringify(message))), denied);
            assert.throws(() => verify(artifact, ack), denied);
            assert.throws(() => verify(message, ack, 'auto'), denied);
        """)

    def test_unselected_ticket_confirmed_during_probe(self):
        self.node("""
            import { syncBuiltinESMExports } from 'node:module';
            import { confirmDisplay } from './integrations/node/review-desk.mjs';
            const selected = [slots[1]];
            const { id } = offerReview(request, selected, host);
            const probe = {id, nonce:'b'.repeat(64), format:'premisewire/review-probe/1'};
            const { reviewer, caseId, database } = host;
            const audit = JSON.parse(fs.readFileSync(host.pending, 'utf8'))[1];
            const inode = fs.statSync(host.feed).ino;
            const read = fs.readSync;
            let changed = false;
            fs.readSync = function(fd, ...args) {
              if (!changed && fs.fstatSync(fd).ino === inode) {
                changed = true;
                confirmDisplay(database, {reviewer, caseId,
                  shown:[{id:audit.id, ticket:audit.ticket}]});
              }
              return read(fd, ...args);
            };
            syncBuiltinESMExports();
            assert.throws(() => confirmReview(request, probe, selected, host), denied);
            assert.ok(changed);
            assert.throws(() => offerReview(request, selected, host), denied);
        """)
