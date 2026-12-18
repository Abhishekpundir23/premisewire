"""Read the selected historical destination in Node.js and compare it to Python."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from experiments.direction.corpus import cases
from premisewire import canonical
from premisewire.review_direction import review_destination

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_PREAMBLE = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { reviewDestination } from './integrations/node/review-direction.mjs';

const input = JSON.parse(readFileSync(0, 'utf8'));
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], timeout=10, text=True)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for the review destination reader")
class ReviewDirectionNode(unittest.TestCase):
    def node(self, source, data=None):
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _PREAMBLE + source],
            input=canonical(data),
            capture_output=True,
            cwd=_ROOT,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        return proc.stdout

    def test_both_directions_match_jobs_and_python(self):
        records = cases()
        self.assertEqual(len(records), 64)
        raw = self.node(
            "console.log(JSON.stringify(input.map(([row, field]) => reviewDestination(row, field))));",
            [[c.row, c.field] for c in records],
        )
        for c, result in zip(records, json.loads(raw), strict=True):
            expected = dict(
                id=c.row["id"],
                field=c.field,
                revision=c.row["cause"]["revision"],
                after=c.after,
                now="unverified",
            )
            self.assertEqual(canonical(result), canonical(expected))
            self.assertEqual(canonical(result), canonical(review_destination(c.row, c.field)))

    def test_checks_unselected_pair_and_never_returns_it(self):
        self.node(r"""
          const id = 'a'.repeat(48);
          const status = ['unknown', 'supported'];
          const receipt_current = [true, false];
          const row = {id, attention:'new', cause:{kind:'change', revision:256,
            fields:{status,receipt_current}}};
          const saved = structuredClone(row);
          for (const [field,after] of [['status','supported'], ['receipt_current',false]]) {
            assert.deepEqual(reviewDestination(row,field),
              {id, field, revision:256, after, now:'unverified'});
          }
          assert.deepEqual(row,saved);
          for (const bad of [[],[true],[true,true],[true,0],[null,false],
                             [false,,],[true,false,true], Object.assign([true,false],{x:1})]) {
            row.cause.fields.receipt_current=bad;
            assert.throws(()=>reviewDestination(row,'status'));
          }
          row.cause.fields.receipt_current=receipt_current;
          for (const bad of [['unknown','unknown'], ['PASS','refuted'], ['unknown',null],
                             [false,true], 'OK', {}, ['supported',,]]) {
            row.cause.fields.status=bad;
            assert.throws(()=>reviewDestination(row,'receipt_current'));
          }
        """)

    def test_requires_exact_projection_and_selected_field(self):
        self.node(r"""
          const fields = {status:['supported','refuted']};
          const cause = {kind:'change',revision:2,fields};
          const row = {id:'n_1-x',attention:'new',cause};
          assert.equal(reviewDestination(row,'status').after,'refuted');
          for (const key of [null, undefined, 'receipt', 'receipt_current', 'both', ['status'],
                             'constructor', '__proto__']) {
            assert.throws(()=>reviewDestination(row,key));
          }
          const reject = r => assert.throws(()=>reviewDestination(r,'status'));
          for (const id of ['','A','a\n','1x','a'.repeat(49),null,['a']]) reject({...row,id});
          for (const revision of [0,1,2.5,257,'2',true]) reject({...row,cause:{...cause,revision}});
          for (const kind of ['access','lost','restored','withheld']) {
            reject({...row,cause:{kind}});
            reject({...row,cause:{...cause,kind}});
          }
          for (const attention of ['open','clear']) {
            reject({...row,attention});
            reject({...row,attention,cause:null});
          }
          for (const bad of [null, [], {}, Object.create(row), {...row,ticket:'private'},
                             {...row,cause:{...cause,context:'extra'}},
                             {...row,cause:{...cause,fields:{...fields,another:[true,false]}}}]) {
            reject(bad);
          }
        """)

    def test_fresh_stdio_lookup(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        host, _ = _write_case(root, "mira")
        host["caseId"] = host.pop("case_id")
        host["python"] = sys.executable
        self.node(
            """
            import { openReviewTool } from './integrations/node/review-tool.mjs';
            const tool = await openReviewTool(input);
            try {
              const row = await tool.get('brief');
              assert.deepEqual(reviewDestination(row,'status'), {
                id:'brief',field:'status',revision:3,after:'supported',now:'unverified'
              });
              assert.equal(reviewDestination(await tool.get('audit'),'receipt_current').after,false);
              const held = await tool.get('handoff');
              assert.throws(()=>reviewDestination(held,'status'));
            } finally {
              await tool.close();
            }
            """,
            {k: str(v) for k, v in host.items()},
        )
