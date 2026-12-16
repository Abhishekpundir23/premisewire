"""Cross-runtime feed transfers, including overlapping caches and damaged splices."""

import json
import shutil
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.github import capture_run
from premisewire.observer import NeedFullFeed, build_feed, feed_delta, restore_feed

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { buildFeedDelta, NeedFullFeed, restoreRunFeed, verifyRunFeed }
  from './integrations/node/observer.mjs';

const data = JSON.parse(readFileSync(0, 'utf8'));
const caseId = 'release';
const invalid = error => error instanceof Error && !(error instanceof NeedFullFeed);
const wire = value => new Uint8Array(Buffer.from(encode(value) + '\\n'));
"""


def _capture(attempt, group):
    names = ["10", "2", "Tests 🧪"]
    run = dict(
        databaseId=51,
        workflowDatabaseId=5,
        attempt=attempt,
        url=f"https://github.com/example/paintbox/actions/runs/51/attempts/{attempt}",
        headSha="b" * 40,
        status="completed",
        conclusion="success",
        jobs=[
            dict(name=name, databaseId=group * 10 + i, status="completed", conclusion="success")
            for i, name in enumerate(names)
        ],
    )
    return capture_run(run, run["headSha"], names)


_A, _B, _C = (_capture(i, i) for i in range(1, 4))


def _feed(*samples):
    return build_feed(case_id="release", samples=list(samples))


def _head(feed):
    samples = feed["samples"]
    return dict(
        case="release",
        revision=len(samples),
        digest=feed["digest"],
        fingerprint=samples[-1] and samples[-1]["fingerprint"],
    )


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for feed transfer")
class FeedDeltaNode(unittest.TestCase):
    def node(self, data, script):
        result = subprocess.run(
            [_NODE, "--input-type=module", "-e", _START + script],
            cwd=_ROOT,
            input=canonical(data),
            encoding="utf-8",
            timeout=30,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_cross_language_bytes_at_every_offset_including_noop_and_outage(self):
        samples = [_A, _B, None, _B, _C, None]
        histories = [_feed(*samples[:i]) for i in range(1, len(samples) + 1)]
        packets = []
        for target in histories:
            for cache in histories[: len(target["samples"])]:
                change = feed_delta(target, since=_head(cache))
                packets.append([target, cache, canonical(change)])
        results = self.node(
            [histories[-1], packets],
            r"""
            const [latest, packets] = data;
            const rows = packets.map(([target, base, delta]) => {
              const since = verifyRunFeed(wire(base), {caseId, expected: base.digest});
              const options = {caseId, expected: target.digest};
              const packet = buildFeedDelta(wire(target), {since});
              assert.equal(encode(packet), delta);
              assert.deepEqual(buildFeedDelta(encode(target), {since}), packet);
              assert.deepEqual(buildFeedDelta(target, {since}), packet);
              assert.deepEqual(restoreRunFeed(delta, {...options, base}), target);
              assert.deepEqual(restoreRunFeed(packet, {...options, base: wire(base)}), target);
              // An in-flight transfer may arrive after another receiver advanced further.
              assert.deepEqual(restoreRunFeed(wire(packet), {...options, base: latest}), target);
              return encode(packet);
            });
            console.log(JSON.stringify(rows));
            """,
        )
        for (target, cache, _), wire in zip(packets, results, strict=True):
            rebuilt = restore_feed(
                wire.encode(), base=cache, case_id="release", expected=target["digest"]
            )
            self.assertEqual(rebuilt, target)

    def test_missing_cache_is_distinct_from_invalid_checkpoints_and_wire(self):
        short, base, target = _feed(_A), _feed(_A, None), _feed(_A, None, _B)
        change = feed_delta(target, since=_head(base))
        for cache in (short, None):
            with self.assertRaises(NeedFullFeed):
                restore_feed(change, base=cache, case_id="release", expected=target["digest"])
        self.node(
            [short, base, target, _head(base), change],
            r"""
            const [short, base, target, since, delta] = data;
            const expected = target.digest;
            const apply = (value, options = {}) => restoreRunFeed(value, {caseId, expected, ...options});
            for (const cache of [null, undefined, short]) {
              assert.throws(() => apply(delta, {base:cache}), NeedFullFeed);
            }
            for (const patch of [
              {case: 'other'}, {revision: true}, {revision: 4}, {revision: 0},
              {digest: target.digest}, {fingerprint: target.samples[0].fingerprint},
              {outcome: 'advanced'},
            ]) {
              assert.throws(() => buildFeedDelta(target, {since: {...since, ...patch}}), invalid);
            }
            const text = encode(delta);
            const {base: pin, digest, ...fields} = delta;
            for (const value of [
              null, {digest, ...fields}, {base: pin, ...fields}, {...delta, extra: 1},
              {...delta, case: 'other'}, {...delta, offset: false}, {...delta, offset: 0},
              {...delta, offset: 256}, {...delta, base: 'not-a-pin'},
              {...delta, samples: null}, {...delta, digest: base.digest}, text+'\r\n',text+'\n\n',
              '{"offset":2,'+text.slice(1),text.replace('"offset":2','"offset":2.0'),
              Buffer.from([255]), Buffer.alloc(8 * 1024 * 1024 + 1),
            ]) assert.throws(() => apply(value), invalid);
            assert.throws(() => apply({...delta, case: 'X'}, {caseId: 'X'}), invalid);
            assert.throws(() => apply(delta, {base, expected: undefined}), invalid);
            assert.throws(() => apply(delta, {base, expected: base.digest}), invalid);
            assert.throws(() => apply({...delta, base: target.digest}, {base}), invalid);
            for (const malformed of [{...base, digest: target.digest}, encode(base)+'\n\n',
                  {...base, samples: [...base.samples, null]}, JSON.stringify(base)]) {
              assert.throws(() => apply(delta, {base: malformed}), invalid);
              assert.throws(() => buildFeedDelta(malformed, {since}), invalid);
            }
            """,
        )

    def test_splice_rejects_regression_reuse_and_matching_tip_fork(self):
        prefix = _feed(_A, _B, None)
        bad = []
        for samples in [[_A], [_capture(3, 1)], [None, _B], [_B, _B]]:
            # Supply a digest of the normalized combined history so a digest-only
            # reader would miss both invalid transitions and repeated wire samples.
            pins = [_A["fingerprint"], _B["fingerprint"], None]
            for entry in samples:
                pin = entry and entry["fingerprint"]
                if pins[-1] != pin:
                    pins.append(pin)
            digest = sha256(canonical([prefix["format"], "release", pins]).encode()).hexdigest()
            delta = dict(
                format="premisewire/run-delta/1",
                case="release",
                offset=3,
                base=prefix["digest"],
                digest=digest,
                samples=samples,
            )
            bad.append([prefix, delta])
        target = _feed(_A, _B, _C)
        fork = _feed(_A, None, _C)
        bad.append([fork, feed_delta(target, since=_head(_feed(_A)))])
        for cache, change in bad:
            with self.assertRaises(WireError):
                restore_feed(change, base=cache, case_id="release", expected=change["digest"])
        self.node(
            bad,
            """
            for (const [base, delta] of data) {
              const options = {caseId, base, expected: delta.digest};
              assert.throws(() => restoreRunFeed(delta, options), invalid);
            }
            """,
        )
