"""Reissue a complete report on the other runtime against the same private review desk."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _change, _write_case
from premisewire import WireError, canonical
from premisewire.review_desk import ReviewDesk
from premisewire.review_refs import resolve_review_refs, review_refs, review_values

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_SLOTS = [dict(id="brief", field="status"), dict(id="audit", field="receipt_current")]
_START = """
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { reviewRefs, resolveReviewRefs, reviewValues } from './integrations/node/review-refs.mjs';

const { host, slots, draft, extra } = JSON.parse(readFileSync(0, 'utf8'));
const read = (options=host) => resolveReviewRefs(draft, slots, options);
"""


def _host(config):
    return {"caseId" if key == "case_id" else key: str(value) for key, value in config.items()}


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
class ReviewRefsNode(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "review #1 ? %"
        self.host, self.notes = _write_case(self.root, "mira")
        self.refs = review_refs(_SLOTS, **self.host)

    def node(self, code, *, extra=None):
        data = dict(host=_host(self.host), slots=_SLOTS, draft=canonical(self.refs), extra=extra)
        proc = subprocess.run(
            [_NODE, "--no-warnings", "--input-type=module", "-e", _START + code],
            cwd=_ROOT,
            input=canonical(data),
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(proc.stderr)
        if proc.stdout:
            return json.loads(proc.stdout)

    def test_both_runtime_directions_and_independently_requested_order(self):
        expected = [
            dict(id="brief", field="status", revision=3, after="supported", now="unverified"),
            dict(id="audit", field="receipt_current", revision=2, after=False, now="unverified"),
        ]
        before = self.host["database"].read_bytes()
        refs = self.node(
            r"""
            const refs = reviewRefs(slots, host);
            assert.equal(JSON.stringify(refs), draft);
            assert.deepEqual(read(), extra);
            assert.deepEqual(reviewValues(slots, host), extra);
            assert.deepEqual(resolveReviewRefs(Buffer.from(draft + '\n'), slots, host), extra);
            assert.deepEqual(resolveReviewRefs(new TextEncoder().encode(draft), slots, host), extra);
            const swapped = JSON.stringify([...refs].reverse());
            assert.throws(() => resolveReviewRefs(swapped, slots, host));
            assert.deepEqual(resolveReviewRefs(swapped, [...slots].reverse(), host), [...extra].reverse());
            assert.deepEqual(reviewRefs([slots[1]],host), [refs[1]]);
            console.log(JSON.stringify(refs));
            """,
            extra=expected,
        )
        self.assertEqual(refs, self.refs)
        self.assertEqual(resolve_review_refs(canonical(refs), _SLOTS, **self.host), expected)
        self.assertEqual(self.host["database"].read_bytes(), before)

    def test_accept_only_the_expected_canonical_array(self):
        self.node(r"""
            const [first,second] = JSON.parse(draft);
            for (const bad of [null, [first, second], first, JSON.stringify([first]),
                JSON.stringify([first, first]), JSON.stringify([first, second, first]),
                JSON.stringify([first, false]), draft + '\n\n', ' ' + draft, draft + '\r\n',
                draft.replace('r1.', 'r2.'), draft.replace('r1.', '\\u00721.'),
                new Uint8Array([0xff]), Buffer.alloc(32769), draft + 'é'.repeat(16384)]) {
              assert.throws(() => resolveReviewRefs(bad, slots, host));
            }
            assert.deepEqual(read(), reviewValues(slots, host));
        """)

    def test_require_a_valid_selection_and_complete_checked_queue(self):
        self.node("""
            const [a,b] = slots;
            for (const bad of [null, [], a, [a,a], [a,,b], [a, Object.create(b)],
                Array(513).fill(a), Object.assign([a], {other:b}), [a,{...b, grant:'both'}],
                [a,{...b, id:'handoff'}], [a,{...b, id:'other'}], [a,{...b, field:'status'}],
                [a,{...b, field:'receipt'}], [a, {...b, id:[b.id]}]]) {
              assert.throws(() => reviewRefs(bad, host));
              assert.throws(() => reviewValues(bad, host));
              assert.throws(() => resolveReviewRefs(draft, bad, host));
            }
            for (const change of [{caseId:'other'}, {reviewer:'jo'}, {expected:'0'.repeat(64)},
                {pending:'-'}, {feed:'-'}, {database:host.database + '.missing'}, {ticket:'x'}]) {
              assert.throws(() => read({...host, ...change}));
            }
            const original = readFileSync(host.pending);
            const queue = JSON.parse(original);
            for (const bad of [[], [...queue,queue[0]], queue.slice(0,2),
                [queue[0], {...queue[1], reviewer:'jo'}, queue[2]],
                [queue[0], queue[1], {...queue[2], ticket:queue[0].ticket}]]) {
              writeFileSync(host.pending, JSON.stringify(bad));
              assert.throws(() => read());
            }
            writeFileSync(host.pending, original.toString() + ' ');
            assert.throws(() => read());
            writeFileSync(host.pending, original);
            const packets = JSON.parse(readFileSync(host.packets));
            packets.at(-1).context = '0'.repeat(64);
            writeFileSync(host.packets, JSON.stringify(packets));
            assert.throws(() => reviewRefs([a], host));
            assert.throws(() => read());
        """)
        self.assertFalse(Path(str(self.host["database"]) + ".missing").exists())

    def test_same_values_from_another_queue_do_not_resolve(self):
        second, _ = _write_case(self.root / "other", "mira")
        self.assertEqual(review_values(_SLOTS, **second), review_values(_SLOTS, **self.host))
        self.node(
            """
            assert.deepEqual(reviewValues(slots,extra), read());
            assert.notDeepEqual(reviewRefs(slots,extra), JSON.parse(draft));
            assert.throws(() => read(extra));
            const wrong = [reviewRefs(slots,extra)[0], JSON.parse(draft)[1]];
            assert.throws(() => resolveReviewRefs(JSON.stringify(wrong),slots,host));
            """,
            extra=_host(second),
        )

    def test_replacing_an_unselected_ticket_changes_every_reference(self):
        # Renew only the held note. The two requested fields are still identical.
        h = self.host
        desk = ReviewDesk(h["database"])
        options = dict(case_id=h["case_id"], expected=h["expected"])
        feed = h["feed"].read_bytes()
        (row,) = desk.prepare(
            feed, **options, reviewer="mira", notes=[dict(self.notes[-1], version=2)]
        )
        pending = json.loads(h["pending"].read_bytes())
        pending[-1]["ticket"] = row["ticket"]
        h["pending"].write_text(canonical(pending))
        packets = desk.explain_pending_reviews(feed, **options, pending=pending)
        h["packets"].write_text(canonical(packets))
        self.node("""
            const refs = reviewRefs(slots,host);
            assert.ok(refs.every((token, i) => token !== JSON.parse(draft)[i]));
            assert.throws(() => read());
            assert.deepEqual(reviewValues(slots,host).map(v => v.after), ['supported',false]);
        """)

    def test_permission_and_publication_changes_stop_delivery(self):
        for event in ("revoke", "publish", "confirm", "unavailable"):
            with self.subTest(event=event):
                self.host, self.notes = _write_case(self.root / event, "mira")
                self.refs = review_refs(_SLOTS, **self.host)
                _change(event, self.host, self.notes)
                self.node("""
                    assert.throws(() => read());
                    assert.throws(() => reviewValues(slots, host));
                    assert.throws(() => reviewRefs(slots, host));
                """)
                with self.assertRaises(WireError):
                    resolve_review_refs(canonical(self.refs), _SLOTS, **self.host)

    def test_confirming_a_neighbor_between_snapshots_suppresses_the_result(self):
        self.node("""
            import fs from 'node:fs';
            import { syncBuiltinESMExports } from 'node:module';
            import { confirmDisplay } from './integrations/node/review-desk.mjs';

            const {id,ticket} = JSON.parse(readFileSync(host.pending)).at(-1);
            const target = fs.statSync(host.feed);
            const original = fs.readSync;
            let saved;
            fs.readSync = function(fd, ...args) {
              const bytes = original(fd, ...args);
              if (!saved && fs.fstatSync(fd).ino === target.ino) {
                saved = confirmDisplay(host.database, {caseId:host.caseId, reviewer:host.reviewer,
                  shown:[{id,ticket}]});
              }
              return bytes;
            };
            syncBuiltinESMExports();
            assert.throws(() => read());
            assert.deepEqual(saved, [{id, outcome:'saved'}]);
        """)
        with self.assertRaises(WireError):
            resolve_review_refs(canonical(self.refs), _SLOTS, **self.host)
