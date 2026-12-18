"""Python and Node exchange the same changes and independently replay every revision."""

import json
import shutil
import subprocess
import unittest
from hashlib import sha256
from pathlib import Path

from premisewire import WireError, canonical
from premisewire.github import capture_run
from premisewire.observer import build_feed
from premisewire.run_patch import feed_patch, inspect_patch, restore_patch

_NODE = shutil.which("node")
_ROOT = Path(__file__).resolve().parents[1]
_START = r"""
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge as encode } from './integrations/node/challenge.mjs';
import { NeedFullFeed, verifyRunFeed } from './integrations/node/observer.mjs';
import { buildRunPatch, restoreRunPatch, inspectRunPatch } from './integrations/node/run-patch.mjs';

const data = JSON.parse(readFileSync(0, 'utf8'));
const caseId = 'release';
const invalid = error => error instanceof Error && !(error instanceof NeedFullFeed);
const wire = value => new Uint8Array(Buffer.from(encode(value) + '\n'));
"""

# Use the full set of 16 jobs. Integer-like keys, prototype names and supplementary
# characters distinguish Unicode scalar order from JS member order and UTF-16 sort.
_NAMES = ["10", "2", "__proto__", "𐀀", "Ｂ", "Tests 🧪"] + [f"Build {i}" for i in range(10)]


def _capture(attempt, *, pending=None, completed=False, partial=False, group=None):
    jobs = []
    for i, name in enumerate(_NAMES):
        if partial and i != 4:
            continue
        phase = (pending or {}).get(name, "completed")
        outcome = "failure" if partial else "success"
        jobs.append(
            dict(
                name=name,
                databaseId=2**53 - 1 - 16 * (group or attempt) - i,
                status=phase,
                conclusion=outcome if phase == "completed" else None,
            )
        )
    run = dict(
        databaseId=42,
        workflowDatabaseId=75,
        attempt=attempt,
        url=f"https://github.com/example/paintbox/actions/runs/42/attempts/{attempt}",
        headSha="a" * 40,
        status="completed" if completed else "in_progress",
        conclusion=("failure" if partial else "success") if completed else None,
        jobs=jobs,
    )
    return capture_run(run, run["headSha"], _NAMES)


def _feed(*samples):
    return build_feed(case_id="release", samples=list(samples))


def _patch(base, target):
    last = base["samples"][-1]
    head = dict(
        case="release",
        revision=len(base["samples"]),
        digest=base["digest"],
        fingerprint=last and last["fingerprint"],
    )
    return feed_patch(target, since=head)


def _supported():
    if not _NODE:
        return False
    version = subprocess.check_output([_NODE, "--version"], text=True, timeout=10)
    return int(version.lstrip("v").split(".")[0]) >= 22


@unittest.skipUnless(_supported(), "Node.js 22+ required for patch transfer")
class RunPatchNode(unittest.TestCase):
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

    def test_all_offsets_and_impact_kinds_with_partial_rerun_and_outage(self):
        a = _capture(1, pending={"𐀀": "queued", "Ｂ": "in_progress"})
        b = _capture(1, pending={"𐀀": "in_progress", "Ｂ": "in_progress"})
        samples = [
            a,
            b,
            _capture(1, pending={"𐀀": "in_progress"}),
            None,
            _capture(1, pending={"𐀀": "in_progress"}),
            _capture(1),
            _capture(1, completed=True),
            _capture(3, completed=True, partial=True),
            _capture(4, completed=True),
        ]
        target = _feed(*samples)
        bases = [_feed(*samples[:i]) for i in range(1, len(samples) + 1)]
        packets = self.node(
            [target, bases],
            """
            const [target, bases] = data;
            const results = bases.map(base => {
              const since = verifyRunFeed(wire(base), {caseId, expected:base.digest});
              const packet = buildRunPatch(wire(target), {since});
              assert.deepEqual(buildRunPatch(target, {since}), packet);
              const options = {caseId, base, expected:target.digest};
              const rebuilt = restoreRunPatch(wire(packet), options);
              assert.deepEqual(rebuilt, target);
              const impact = inspectRunPatch(encode(packet), {...options, base:wire(base)});
              return [encode(packet), encode(impact)];
            });
            console.log(JSON.stringify(results));
            """,
        )
        for base, (wire, details) in zip(bases, packets, strict=True):
            self.assertEqual(wire, canonical(_patch(base, target)))
            options = dict(base=base, case_id="release", expected=target["digest"])
            self.assertEqual(restore_patch(wire.encode(), **options), target)
            self.assertEqual(details, canonical(inspect_patch(wire, **options)))
        changes = json.loads(packets[0][1])["events"]
        self.assertEqual(
            [row["kind"] for row in changes],
            ["jobs", "proof", "outage", "replay", "verdict", "workflow", "verdict", "verdict"],
        )
        self.assertTrue(changes[3]["after_outage"])
        self.assertEqual(changes[6]["skipped_attempts"], 1)
        self.assertEqual(len(json.loads(packets[0][0])["steps"][6]["rows"]), 1)

    def test_each_cached_receipt_is_recomputed_once_per_restore(self):
        a, b, c = (_capture(i, completed=True) for i in (1, 2, 3))
        self.node(
            [_feed(a, None, b, None), _feed(a, None, b, None, c)],
            """
            import { Hash } from 'node:crypto';
            import { buildFeedDelta, restoreRunFeed } from './integrations/node/observer.mjs';
            const [base, target] = data;
            const since = verifyRunFeed(wire(base), {caseId, expected:base.digest});
            const options = {caseId, base, expected:target.digest};
            const cached = base.samples.filter(Boolean);
            // Scope hashes identify a receipt derivation by run, attempt and job names.
            const scopes = cached.map(sample => encode(
              [sample.run_id, sample.attempt, Object.keys(sample.jobs).sort(
                (a,b) => Buffer.compare(Buffer.from(a), Buffer.from(b)))]
            ));
            const update = Hash.prototype.update;
            for (const [build, restore] of [
              [buildRunPatch, restoreRunPatch], [buildFeedDelta, restoreRunFeed]
            ]) {
              const packet = build(target, {since});
              const counts = scopes.map(() => 0);
              Hash.prototype.update = function(input, ...rest) {
                const index = scopes.indexOf(input);
                if (index >= 0) counts[index]++;
                return update.call(this, input, ...rest);
              };
              try {
                assert.equal(encode(restore(packet, options)), encode(target));
                assert.deepEqual(counts, [1,1]);
                assert.equal(encode(restore(packet, options)), encode(target));
                assert.deepEqual(counts, [2,2]);
              } finally {
                Hash.prototype.update = update;
              }
              const damaged = structuredClone(base);
              damaged.samples[0].receipt.status = 'refuted';
              assert.throws(() => restore(packet, {...options, base:damaged}), invalid);
            }
            """,
        )

    def test_checkpoint_recovery_overlap_and_matching_tip_fork(self):
        a, b, c = (_capture(i, completed=True) for i in (1, 2, 3))
        first, base, target = _feed(a), _feed(a, None), _feed(a, None, b)
        latest, fork = _feed(a, None, b, c), _feed(a, b, c)
        self.node(
            [first, base, target, latest, fork, _patch(base, target), _patch(first, latest)],
            """
            const [first, base, target, latest, fork, patch, all] = data;
            const options = {caseId, base, expected: target.digest};
            const since = verifyRunFeed(wire(base), {caseId, expected:base.digest});
            assert.deepEqual(buildRunPatch(encode(target), {since}), patch);
            for (const fields of [{revision:1}, {fingerprint:first.samples[0].fingerprint},
                                  {case:'other'}, {digest:first.digest}, {extra:null}]) {
              assert.throws(() => buildRunPatch(target, {since:{...since, ...fields}}), invalid);
            }
            for (const check of [restoreRunPatch, inspectRunPatch]) {
              for (const cache of [null, undefined, first]) {
                assert.throws(() => check(patch, {...options, base:cache}), NeedFullFeed);
              }
              assert.throws(() => check(all, {base:fork, caseId, expected:latest.digest}), invalid);
              assert.throws(() => check(patch, {...options, expected:latest.digest}), invalid);
              assert.throws(() => check(patch, {...options, caseId:'other'}), invalid);
              assert.throws(() => check(patch, {...options, base:fork}), invalid);
              const original = check(patch, options);
              assert.deepEqual(check(patch, {...options, base:latest}), original);
            }
            const restored = restoreRunPatch(patch, options);
            patch.steps[0].rows.length = 0;
            base.samples[0].jobs = {};
            assert.deepEqual(restored, target);
            """,
        )

    def test_noncanonical_rows_and_wire_are_rejected_even_with_matching_digest(self):
        base = _feed(_capture(1, pending={"10": "queued", "2": "queued"}))
        target = _feed(*base["samples"], _capture(1))
        change = _patch(base, target)
        (step,) = change["steps"]
        first, second = step["rows"]
        old = base["samples"][0]["jobs"][sorted(_NAMES)[2]]
        redundant = [2, old["id"], old["status"], old["conclusion"]]
        bad = [
            dict(step, rows=rows)
            for rows in (
                [second, first],
                [first, first, second],
                [first, second, redundant],
                [first, second, [2, None, "missing", None]],
                [[False, *first[1:]], second],
                [[-1, *first[1:]], second],
                [first, [16, *second[1:]]],
                [first, second + [None]],
                [first],
                None,
            )
        ] + [dict(step, extra=False), dict(step, conclusion=""), dict(step, attempt=True)]
        invalid_packets = [dict(change, steps=[item]) for item in bad]
        for packet in invalid_packets:
            with self.assertRaises(WireError):
                restore_patch(packet, base=base, case_id="release", expected=target["digest"])
        self.node(
            [base, change, invalid_packets],
            r"""
            const [base, patch, bad] = data;
            const options = {caseId, base, expected:patch.digest};
            const text = encode(patch);
            for (const value of [
              ...bad, {...patch, offset:true}, {...patch, base:patch.digest},
              {...patch, steps:Array(256).fill(null)}, {...patch, samples:[]},
              {...patch, format:'premisewire/run-delta/1'}, {...patch, steps:null},
              null, text+'\r\n', text+'\n\n', '{"offset":1,'+text.slice(1),
              text.replace('"rows":', '"rows":[],"rows":'),
              text.replace('"attempt":1', '"attempt":1.0'),
              Buffer.from([255]), Buffer.alloc(8 * 1024 * 1024 + 1),
            ]) {
              assert.throws(() => restoreRunPatch(value, options), invalid);
              assert.throws(() => inspectRunPatch(value, options), invalid);
            }
            """,
        )

    def test_apparently_authorized_splices_still_check_all_prior_job_ids_and_redundancy(self):
        a, b = (_capture(i, completed=True) for i in (1, 2))
        base = _feed(a, b, None)
        # Each transfer would have the expected digest if validation checked
        # only the most recent transition, or collapsed repeated wire samples.
        bad = []
        for current in [_capture(3, group=1, completed=True), b]:
            packet = _patch(_feed(b, None), _feed(b, None, current))
            pins = [a["fingerprint"], b["fingerprint"], None, current["fingerprint"]]
            if current == b:
                packet["steps"] *= 2
            material = canonical([base["format"], "release", pins]).encode()
            packet.update(offset=3, base=base["digest"], digest=sha256(material).hexdigest())
            with self.assertRaises(WireError):
                restore_patch(packet, base=base, case_id="release", expected=packet["digest"])
            bad.append(packet)
        self.node(
            [base, bad],
            """
            const [base, bad] = data;
            for (const patch of bad) {
              const options = {base, caseId, expected:patch.digest};
              assert.throws(() => restoreRunPatch(patch, options), invalid);
              assert.throws(() => inspectRunPatch(patch, options), invalid);
            }
            """,
        )
