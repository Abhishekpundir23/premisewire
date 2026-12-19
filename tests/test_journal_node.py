"""Exchange actual PWJ1 and PWC1 bytes with the independent Node.js journal."""

import json
import shutil
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path

from experiments.changes.oracle import windows
from experiments.changes.scenarios import cases, stress_case
from experiments.visibility.reference import boundaries, pairs
from premisewire import Journal, WireError, canonical, packet, parse

_ROOT = Path(__file__).resolve().parents[1]
_NODE = shutil.which("node")
_PRELUDE = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Journal } from './integrations/node/journal.mjs';
import { Writer } from './integrations/node/writer.mjs';
const data = JSON.parse(readFileSync(0, 'utf8'));
const fromHex = wire => Buffer.from(wire, 'hex');
"""
_EXCHANGE = """
const outputs = data.map(({host, opening, since, target, goal, wires}) => {
  const empty = new Journal({ policy: host.policy, receiver: host.receiver });
  const base = empty.apply(fromHex(opening), {target: since});
  const journal = new Journal(host);
  const updates = [false,true].map((cached,i) => {
    const options = {target, cache: cached ? host.events : null};
    const bytes = fromHex(wires[i]);
    const restored = base.apply(bytes, options);
    assert.deepEqual(restored.pins, journal.pins);
    assert.deepEqual(restored.events, journal.events);
    assert.deepEqual(restored.boundaries, journal.boundaries);
    assert.equal(restored.apply(bytes, options), restored);
    return journal.update({since, cached}).toString('hex');
  });
  return [updates, journal.pins, journal.visibility(goal, {since})];
});
console.log(JSON.stringify(outputs));
"""


def supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(supported(), "Node.js 22+ required for journal exchange")
class JournalNodeTests(unittest.TestCase):
    def node(self, code, request):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _PRELUDE + code],
            cwd=_ROOT,
            input=canonical(request),
            text=True,
            capture_output=True,
            timeout=45,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def exchange(self, rows):
        requests, expected = [], []
        for policy, events, goal, start, suffix in rows:
            opening = boundaries([start]) if start else []
            base = Journal(policy, "desk", start, boundaries=opening)
            groups = opening + suffix
            result = Journal(policy, "desk", events, boundaries=groups)
            host = dict(
                receiver="desk",
                policy=asdict(policy),
                events=packet(policy, events)["events"],
                boundaries=groups,
            )
            requests.append(
                dict(
                    host=host,
                    opening=base.update().hex(),
                    since=base.pin,
                    target=result.pin,
                    goal=goal,
                    wires=[result.update(base.pin, cached=k).hex() for k in (False, True)],
                )
            )
            expected.append((base, result, events, goal))
        replies = self.node(_EXCHANGE, requests)
        for (updates, pins, report), (base, result, events, goal) in zip(
            replies, expected, strict=True
        ):
            self.assertEqual(tuple(pins), result.pins)
            self.assertEqual(report, result.visibility(goal, since=base.pin))
            for cached, wire in zip((False, True), updates, strict=True):
                frame = bytes.fromhex(wire)
                self.assertEqual(frame, result.update(base.pin, cached=cached))
                restored = base.apply(frame, target=result.pin, cache=events if cached else None)
                self.assertEqual(restored.events, result.events)
                self.assertEqual(restored.boundaries, result.boundaries)

    def test_transfer_openings_in_both_directions(self):
        rows = []
        for _, policy, events, goal, _ in cases():
            for start, paths in windows(events):
                groups = boundaries(pairs(paths[-1]))
                if len(rows) % 2:
                    groups[0]["kind"] = "gap"
                rows.append((policy, events, goal, start, groups))
        self.assertEqual(len(rows), 513)
        self.exchange(rows)

    def test_mixed_writer_batches_empty_updates_and_cross_group_withdrawals(self):
        _, policy, events, goal, _ = stress_case()
        # Deliver one report per source at each stage despite the writer-sorted packet.
        batches = [events[i::4] for i in range(4)]
        self.exchange(
            [
                (policy, events, goal, (), boundaries(batches)),
                (policy, events, goal, batches[0], boundaries(batches[1:], lost=1)),
                (policy, events, goal, events, []),
                (policy, (), goal, (), []),
            ]
        )

    def test_node_originated_unicode_and_alternate_publication(self):
        policy, events = parse(
            "wire 1 timing\nsource constructor p p.q\nsource a- p\nsource a p\n"
            'a-:1 + p "📆"\n'
            'a:1 + p "परीक्षण ✅ café \\u0301"\n'
            'constructor:1 + !p "\\ufeffCorrection"\n'
            'constructor:2 - constructor:1 "Wrong day"'
        )
        base = Journal(policy, "desk", events[:2], boundaries=boundaries([events[:2]]))
        saved = Journal(policy, "desk", events, boundaries=boundaries([events[:2], events[2:]]))
        other = Journal(
            policy, "desk", events, boundaries=boundaries([events[:2], events[2:3], events[3:]])
        )
        replies = self.node(
            r"""
            const host = {policy: data, receiver: 'desk'};
            const empty = new Journal(host);
            const writer = agent => new Writer({policy: empty.policyId, sources: data.sources, agent});
            const a = writer('a'), b = writer('a-'), c = writer('constructor');
            const first = [b.assert('p','📆'), a.assert('p','परीक्षण ✅ café \u0301')];
            const bad = c.assert('!p','\ufeffCorrection');
            const fix = c.retract(bad,'Wrong day');
            const events = [a,b,c].flatMap(w => w.packet().events);
            const journal = groups => new Journal({...host, events,
                boundaries: groups.map(ids => ({kind:'commit',events:ids}))});
            const together = journal([first,[bad,fix]]), separate = journal([first,[bad],[fix]]);
            const since = together.pins[1];
            assert.equal(together.snapshot, separate.snapshot);
            assert.notEqual(together.pin, separate.pin);
            console.log(JSON.stringify([together,separate].map(j => [
                j.pin, j.update({since}).toString('hex'), j.update({since,cached:true}).toString('hex')
            ])));
            """,
            asdict(policy),
        )
        for example, (target, inline, cached) in zip((saved, other), replies, strict=True):
            self.assertEqual(target, example.pin)
            for wire, cache in ((inline, None), (cached, events)):
                frame = bytes.fromhex(wire)
                restored = base.apply(frame, target=target, cache=cache)
                self.assertEqual(restored.events, example.events)
                wrong = other if example is saved else saved
                with self.assertRaises(WireError):
                    base.apply(frame, target=wrong.pin, cache=cache)
