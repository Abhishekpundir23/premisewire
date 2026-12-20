"""Exchange both wire formats and compare complete watcher reports with Node.js."""

import shutil
import subprocess
import unittest
from dataclasses import asdict
from pathlib import Path

from experiments.changes.scenarios import cases
from experiments.visibility.reference import boundaries, pairs
from premisewire import Journal, Watch, canonical, parse, receipt

_NODE = shutil.which("node")
_REPO = Path(__file__).resolve().parents[1]
_PEER = """
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Journal} from './integrations/node/journal.mjs';
import {Watch} from './integrations/node/watch.mjs';
const cases = JSON.parse(readFileSync(0,'utf8'));
for (const {policy, goals, prefix, frames, report, receipts, retry} of cases) {
  const {since, target} = report;
  const start = new Journal({policy, receiver: 'peer'}).apply(Buffer.from(prefix,'hex'), {target: since});
  const base = new Watch(start, goals);
  const end = start.apply(Buffer.from(frames[0],'hex'), {target});
  const verify = ({watch, report: actual}) => {
    assert.deepEqual(actual, report);
    assert.equal(watch.pin, target);
    assert.deepEqual(goals.map(g => watch.receipt(g)), receipts);
    for(const [i, hex] of frames.entries()) {
      const data = Buffer.from(hex,'hex');
      const repeat = watch.advance(data, {target, cache: i ? end.events : null});
      assert.equal(repeat.watch, watch);
      assert.deepEqual(repeat.report, retry);
    }
  };
  for (const [i, hex] of frames.entries()) {
    const data = end.update({since, cached: !!i});
    assert.equal(data.toString('hex'), hex);
    verify(base.advance(data, {target, cache: i ? end.events : null}));
  }
  verify(base.follow(end,{target}));
  verify(Watch.replay(end, goals, {since, target}));
  assert.equal(base.pin, since);
}
console.log(cases.length);
"""


def vector(policy, events, goals, start, suffix):
    earlier = boundaries([start]) if start else []
    before = Journal(policy, "peer", start, boundaries=earlier)
    after = Journal(policy, "peer", events, boundaries=earlier + suffix)
    frames = [after.update(before.pin, cached=mode) for mode in (False, True)]
    base = Watch(before, goals)
    checked, report = base.advance(frames[0], target=after.pin)
    _, retry = checked.advance(frames[0], target=after.pin)
    receipts = [receipt(policy, events, g) for g in goals]
    if [checked.receipt(g) for g in goals] != receipts:
        raise AssertionError("watch disagreed with the full reader")
    return dict(
        policy=asdict(policy),
        goals=goals,
        prefix=before.update().hex(),
        frames=[frame.hex() for frame in frames],
        report=report,
        receipts=receipts,
        retry=retry,
    )


@unittest.skipUnless(_NODE, "requires Node.js 22 or later")
class PeerTests(unittest.TestCase):
    def test_checked_updates_local_follow_restart_and_retry(self):
        vectors = []
        for i, (_, policy, events, goal, _) in enumerate(cases()):
            goals = sorted({x for names in policy.sources.values() for x in names} | {goal})
            cut = i % (len(events) + 1)
            groups = boundaries(pairs(events[cut:]))
            if groups and i % 2 and len(groups[0]["events"]) > 1:
                groups[0]["kind"] = "gap"
            vectors.append(vector(policy, events, goals, events[:cut], groups))
        policy, events = parse("""wire 1 reserved
source constructor constructor
source proof delivery
rule one safe <- constructor
rule two !safe <- !delivery
rule gates finish <- safe & delivery
constructor:1 + constructor "Chargé 📬"
proof:1 + !delivery "Mistake"
proof:2 - proof:1 "Corrected"
proof:3 + delivery "Scanned"
""")
        for i in range(5):
            vectors.append(
                vector(
                    policy,
                    events,
                    ["safe", "finish", "constructor"],
                    events[:i],
                    boundaries([[e] for e in events[i:]]),
                )
            )
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _PEER],
            input=canonical(vectors).encode(),
            cwd=_REPO,
            capture_output=True,
            timeout=40,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode()[:1800])
        self.assertEqual(int(result.stdout), len(vectors))
