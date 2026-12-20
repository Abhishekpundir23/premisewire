# Keep several release decisions current in Node.js

A lab withdraws a test result while a reviewer is offline. Packing a replacement and the withdrawal into one save would hide the interruption. The reviewer needs to know which answers changed between saves and which evidence still supports the current ones.

`Watch` applies a [journal update](journal.md) once for all the selected questions. An exact retry produces an empty interval. The earlier watch stays available if the application needs to examine or retry that interval.

## Try a withdrawal and a replacement

Run at the repository root with Node.js 22 or newer. This example uses a local publisher as the trusted source of the closing pin. In production, obtain that pin independently of the packet and check its authority and freshness.

```sh
node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import { Journal } from './integrations/node/journal.mjs';
import { Watch } from './integrations/node/watch.mjs';
import { Writer } from './integrations/node/writer.mjs';

const policy = {
  name: 'build',
  sources: { lab: ['pass', 'signed'] },
  rules: [{ id: 'ship', head: 'ready', body: ['pass', 'signed'] }],
};
const host = { policy, receiver: 'release' };
const root = new Journal(host);
const lab = new Writer({ agent: 'lab', policy: root.policyId, sources: policy.sources });
const commit = (...events) => ({ kind: 'commit', events });
const passed = lab.assert('pass', 'Initial run');
const first = commit(passed, lab.assert('signed', 'Lab signoff'));
const saved = new Journal({ ...host, events: lab.packet().events, boundaries: [first] });
const review = new Watch(saved, ['ready', 'signed']);

const error = commit(lab.retract(passed, 'Wrong build'));
const fix = commit(lab.assert('pass', 'Rerun on the correct build'));
const current = new Journal({
  ...host, events: lab.packet().events, boundaries: [first, error, fix],
});
const since = saved.pin, target = current.pin;
const frame = current.update({ since });
const { watch, report } = review.advance(frame, { target });
assert.equal(report.answers.ready.findings.returned, 'yes');
assert.equal(report.answers.ready.evidence_changed, true);
assert.deepEqual(watch.receipt('signed'), review.receipt('signed'));
assert.equal(watch.advance(frame, { target }).report.events, 0);
console.log(report.steps.map(step => step.changes.ready.status).join(' -> '));
console.log(Object.keys(watch.receipt('ready').facts));

const small = current.update({ since, cached: true });
assert.deepEqual(review.advance(small, { target, cache: current.events }).report, report);
assert.deepEqual(review.follow(current, { target }).report, report);
assert.deepEqual(Watch.replay(current, review.goals, { target, since }).report, report);

assert.deepEqual(review.plan(current, { target }), {
  strategy: 'incremental', publications: 2, rules: 1, potential: 2,
});
for (const strategy of ['incremental', 'batch', 'auto']) {
  const result = review.advance(frame, { target, strategy });
  assert.deepEqual(result.report, report);
  assert.deepEqual(result.watch.receipt('ready'), watch.receipt('ready'));
  assert.deepEqual(review.follow(current, { target, strategy }).report, report);
  assert.deepEqual(Watch.replay(current, review.goals, { target, since, strategy }).report, report);
}
JS
```

The output shows `unknown -> supported`. The release is ready again with evidence from `lab:2` and `lab:4`. The signoff stayed unchanged throughout. If the lab published the withdrawal and rerun together, the release would stay supported with a change to its evidence.

## Choose a starting point

- Use `new Watch(journal, goals)` for an already trusted opening. Supply a validated policy to the journal and an array of 1–128 distinct declared unsigned goals to the watch. The watch exposes its sorted `goals`, current `journal` and journal `pin`.
- Use `watch.advance(frame, { target })` to check an incoming PWJ1 frame before evaluating it. For a PWC1 frame supply `cache` containing the exact closing events, including the saved prefix.
- Use `watch.follow(journal, { target })` when the application has already checked the local journal. It must match the trusted target and extend the saved publication history at the exact opening position.
- Use `Watch.replay(journal, goals, { target, since })` after rebuilding the local journal on restart. Omit `since` to start at the empty journal. Save the opening pin and chosen goals if a lost reply might require reconstructing the original report. The watch itself lives in memory.
- All three update methods return `{ watch, report }`. Save the returned watch for the next call. Failure leaves the old watch unchanged. A verified repeat at the current pin returns the same watch with zero new steps.

## Read the result

`watch.receipt(goal)` returns the standard receipt for a watched goal. Its fact hashes cover active observations on every path to that goal, including inactive or opposing paths. Extracting one receipt reads just its input buckets.

The report has one step per new commit or gap. Each step lists the event IDs and an entry under `changes` for each goal whose verdict or evidence changed. A group can leave this object empty. A withdrawal cancels its own assertion if both belong to the same group. A replacement with the same sign and a new ID still changes evidence.

`report.answers[goal]` compares the opening and closing status and evidence and gives the [visibility findings](visibility.md). A gap retains both endpoints. Findings that lack a witness become `unknown` when any new boundary is missing. The opening can already be in conflict. Use `journal.visibility(goal, { since })` for hypothetical decisions inside a group.

`report.events` counts all new events. `report.work.hashed` counts newly hashed relevant assertions, even if later withdrawn. `report.work.rules` counts the rules an incremental evaluator would check after any immediate input or derived premise changed status. The counters exclude initialization, journal checks, state copies and receipt formatting. The host still pays for those operations.

## Choose how to evaluate an interval

`advance`, `follow` and `Watch.replay` accept an optional `strategy` in the same object as the trusted target. Each method produces the same report, including the logical rule count, for all three strategies.

- `incremental` checks affected rules after each save and stops when changes no longer propagate.
- `batch` evaluates each watched rule once across all publication endpoints. Each position in a pair of bit masks records positive and negative support. A conflict blocks both signs as premises. Each save still has its own position, and a gap leaves the interior unresolved.
- `auto` is the default. It applies the [fixed selection rule](../../experiments/watch_batch/PLAN.md) before evaluating the answers.

Use `review.plan(current, { target })` on a checked local journal to inspect the automatic choice. The method checks the target and the exact saved opening. It leaves the view unchanged. Its `publications` field counts new commits and gaps. Its `rules` field counts all rules on paths to watched goals. For each publication, the planner counts every rule whose head a mentioned input could affect, including opposing rules and inactive paths. A withdrawal counts the input it removes. Two inputs reaching the same rule in one publication count once. The sum of those counts is `potential`.

The planner selects batch for at least eight publications if the potential averages at least eight rules per publication and totals at least four times the watched rule count. A replacement can preserve a verdict, so actual propagation may stop early. This estimate offers no speed guarantee. The strategies require the same verified journal, and no strategy choice travels on the wire.
