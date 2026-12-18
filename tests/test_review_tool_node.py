"""Exercise a persistent Node.js MCP client against the installed Python server."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.review_tool_demo import _write_case
from premisewire import canonical

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_START = r"""
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { openReviewTool } from './integrations/node/review-tool.mjs';

const host = JSON.parse(readFileSync(0, 'utf8'));
const unavailable = { message: 'Review unavailable. Ask the host to refresh the review.' };
const brief = {
  id: 'brief', attention: 'new',
  cause: { kind: 'change', revision: 3, fields: { status: ['refuted', 'supported'] } }
};
"""


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for the review MCP client")
class ReviewToolNode(unittest.TestCase):
    def node(self, script, peer=None):
        root = Path(self.enterContext(TemporaryDirectory())) / "private review #1 %"
        host, _ = _write_case(root, "mira")
        if peer:
            (root / "premisewire.py").write_text(peer, encoding="utf-8")
        host["caseId"] = host.pop("case_id")
        host["python"] = sys.executable
        proc = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            input=canonical({k: str(value) for k, value in host.items()}),
            cwd=_ROOT,
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(proc.stderr, "")

    def test_only_requested_projection_and_repeated_queries(self):
        self.node(
            r"""
            const tool = await openReviewTool(host);
            try {
              host.reviewer = 'jo';
              host.feed = 'different.json';
              const first = tool.get('brief');
              await assert.rejects(tool.get('audit'), unavailable);
              const result = await first;
              assert.deepEqual(result, brief);
              result.cause.fields.status[0] = 'unknown';
              assert.deepEqual(await tool.get('audit'), {
                id: 'audit', attention: 'new',
                cause: { kind: 'change', revision: 2, fields: { receipt_current: [true, false] } }
              });
              assert.deepEqual(await tool.get('handoff'), {
                id: 'handoff', attention: 'new', cause: { kind: 'withheld' }
              });
              for (const bad of ['unknown', 'BRIEF', 'brief\n', { id: 'brief' }, host.pending, null]) {
                await assert.rejects(tool.get(bad), unavailable);
              }
              assert.deepEqual(await tool.get('brief'), brief);
            } finally {
              await tool.close();
            }
            await tool.close();
            await assert.rejects(tool.get('brief'), unavailable);
            """
        )

    def test_other_ticket_confirmed_by_host_between_calls(self):
        self.node(
            r"""
            const tool = await openReviewTool(host);
            try {
              assert.deepEqual(await tool.get('brief'), brief);
              const {id, ticket} = JSON.parse(readFileSync(host.pending, 'utf8'))[1];
              const saved = execFileSync(host.python, [
                '-m', 'premisewire', 'observer', 'confirm-display', host.database,
                '--case', host.caseId, '--reviewer', host.reviewer, '--shown', '-'
              ], {input: JSON.stringify([{id, ticket}]), encoding: 'utf8'});
              assert.deepEqual(JSON.parse(saved), [{id: 'audit', outcome: 'saved'}]);
              await assert.rejects(tool.get('brief'), unavailable);
              await assert.rejects(tool.get('audit'), unavailable);
            } finally {
              await tool.close();
            }
            await assert.rejects(openReviewTool(host), unavailable);
            """
        )

    def test_queue_corruption_and_recovery_without_relaunch(self):
        self.node(
            r"""
            const tool = await openReviewTool(host);
            try {
              assert.deepEqual(await tool.get('brief'), brief);
              const packets = readFileSync(host.packets);
              writeFileSync(host.packets, JSON.stringify(JSON.parse(packets).slice(0, 2)));
              await assert.rejects(tool.get('brief'), unavailable);
              writeFileSync(host.packets, packets);
              assert.deepEqual(await tool.get('brief'), brief);
            } finally {
              await tool.close();
            }
            """
        )

    def test_startup_failures_do_not_forward_private_paths_or_diagnostics(self):
        self.node(
            r"""
            for (const patch of [{reviewer: 'jo'}, {pending: '-'}, {feed: host.feed + '.absent'},
                                 {python: host.python + '.absent'}]) {
              await assert.rejects(openReviewTool({...host, ...patch}), unavailable);
            }
            """
        )

    def test_unexpected_peer_responses_fail_closed(self):
        # A local protocol double lets the client receive malformed projections
        # that the real Python adapter would never intentionally produce.
        self.node(
            r"""
            import { dirname } from 'node:path';
            process.env.PYTHONPATH = dirname(host.database);
            const result = (row, text = row) => ({
              isError: false, structuredContent: row,
              content: [{type: 'text', text: JSON.stringify(text)}]
            });
            for (const reply of [
              result({...brief, id: 'other'}),
              result({...brief, ticket: 'private'}),
              result({...brief, cause: {...brief.cause, extra: 1}}),
              result({...brief, cause: {...brief.cause, fields: {receipt_current: [true, 0]}}}),
              result({...brief, attention: 'clear'}),
              result(brief, {...brief, id: 'other'}),
              result(brief, 'private message'),
              {...result(brief), isError: true}
            ]) {
              process.env.TEST_REPLY = JSON.stringify(reply);
              const tool = await openReviewTool(host);
              try {
                await assert.rejects(tool.get('brief'), unavailable);
              } finally {
                await tool.close();
              }
            }
            """,
            peer="""
import json, os, sys

tool = dict(name="get_review_cause", annotations=dict(readOnlyHint=True))
for line in sys.stdin:
    request = json.loads(line)
    reply = dict(tools=[tool]) if request["method"] == "tools/list" else json.loads(os.environ["TEST_REPLY"])
    reply["resultType"] = "complete"
    print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=reply)), flush=True)
""",
        )
