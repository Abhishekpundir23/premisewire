# Node.js writer

To investigate a build disagreement, call `explainBuild(left, right, expected)` from [build-explanation.mjs](build-explanation.mjs) with the same trusted context as the build review. A second worker can call `verifyBuildExplanation(bytes, left, right, expected)` with its own histories and context. Pass the original canonical UTF-8 bytes of the explanation. The review and explanation have separate packet formats.

A definite difference identifies the conflicting job positions and the first decisive captures. If the order is uncertain, `question` identifies a desk, two job positions in the pinned list and a local capture interval. Check that desk's original saves after the first capture through the second. The three `outcomes` describe how the comparison would change if the first job was saved before, together with or after the second. The examples and outcomes are hypothetical. Keep the comparison uncertain if the archive cannot answer.

Use [build-answer.mjs](build-answer.mjs) to [check an archive record](../../docs/build-answer.md). Call `answerBuild(explanationBytes, left, right, expected, grant, lookup)`. The host supplies a current grant for this exact question and record. The synchronous `lookup()` returns a publication record. Its `first` array gives the first local save number for each job in question order. Use `null` for a missing number. A receiver calls `verifyBuildAnswer(answerBytes, explanationBytes, left, right, expected, grant, lookup)` with independent inputs. Both calls verify the explanation before opening the archive, read once and check the inputs again. Keep the original report alongside the answer. Even a known order may leave the evidence uncertain.

If a complete answer leaves the order uncertain, use [build-followup.mjs](build-followup.mjs)
to [ask one more question](../../docs/build-followup.md). Set
`args = [answerBytes, explanationBytes, left, right, expected, grant, lookup]`.
Both `planBuildFollowup(...args)` and `verifyBuildFollowup(planBytes, ...args)` recheck the
first record once. The second grant and record use the plan digest in their `explanation` field.
Call `answerBuildFollowup(planBytes, ...args, nextGrant, nextLookup)` to check the second
record or prepend the reply bytes to those arguments for `verifyBuildFollowupAnswer`.
Each call reads the first record before and after the second lookup. A missing position
preserves uncertainty. A changed record or grant requires a fresh check.

When a reviewer needs to [reopen both answers](../../docs/build-reopen.md), use
[build-reopen.mjs](build-reopen.mjs). Start with
`review = [replyBytes, planBytes, answerBytes, explanationBytes, left, right, expected]`.
Supply three synchronous readers. The first, `authority()`, returns both current
host decisions in one snapshot. The other two, `lookup(permission)` and
`nextLookup(permission)`, check the approved journal target and read the requested
positions. A single desk can answer both questions using one journal revision.

At acceptance call `bookmarkBuildFollowup(...review, authority, lookup, nextLookup)`.
Protect the returned bookmark separately. Later call
`refreshBuildFollowup(...review, bookmark, authority, lookup, nextLookup)`.
To verify a received packet, prepend its exact bytes to the refresh arguments and
call `verifyBuildFollowupRefresh`. Each complete check samples both decisions
before reading and after every lookup. It reads the first record, the second and
the first again. Only `current` or `replaced` carries the checked second reply in
`current`. A `replan` result carries a fresh first reply in `first` without reading
the second journal. Keep all other results without a current finding.

To check a proposed next step, use [build-actions.mjs](build-actions.mjs) with
the same protected review, bookmark and readers. Keep the rotation under host
control. It shifts the options left by 0–5 positions and defaults to zero.
Letters A through F refer to the resulting order.

```js
import { buildActionMenu, checkBuildAction } from './integrations/node/build-actions.mjs';
import { encodeChallenge } from './integrations/node/challenge.mjs';

const inputs = [...review, bookmark, authority, lookup, nextLookup, 2];
const menu = buildActionMenu(...inputs);
const bytes = Buffer.from(encodeChallenge(menu));
const choices = menu.options.map((action, i) => ['ABCDEF'[i], action]);

// Display menu.facts and choices. Keep the original bytes for the reply.
const checkReply = letter => checkBuildAction(bytes, letter, ...inputs);
```

Pass one uppercase ASCII letter exactly. A missing, malformed or incorrect
proposal throws. The `read` option always throws before either archive opens.
For a host-only recommendation, call `recommendBuildAction(bytes, ...inputs)`
directly. Keep a rejected proposal recorded as a rejection. Both paths return
advice and leave execution to the host.

A reviewer can call `verifyBuildActionMenu(bytes, ...inputs)` with independent
inputs. Verification and both decision paths repeat the permission and record
checks for a valid menu. A change to a sampled approval invalidates the old
bytes even when the visible facts stay the same. Pass at most 4,096 canonical
UTF-8 bytes with no trailing newline.

`keep` and `replace` refer to the second reply and preserve any uncertainty.
When the first record changes, `first` means the new first reply settles the
comparison and `plan` means a new question is needed. With `hold`, withhold
the finding. No suggestion grants permission for another lookup.

To [explain a blocked suggestion](../../docs/build-refusals.md), retain the
menu bytes, exact proposal and rotation. Use the same inputs as above.
The receiver supplies its own live readers and checks the report before
displaying any text.

```js
import { explainBuildRefusal, verifyBuildRefusal } from './integrations/node/build-actions.mjs';

const explainBlocked = proposal =>
  Buffer.from(encodeChallenge(explainBuildRefusal(bytes, proposal, ...inputs)));
const verifyBeforeDisplay = (report, proposal) =>
  verifyBuildRefusal(report, bytes, proposal, ...inputs);
```

Send the canonical report only between trusted readers. Pass at most
1,024 bytes. Display only the string returned by verification. A
malformed proposal or forbidden read gets fixed guidance without calling
any reader. Other proposals trigger a fresh check at both ends. A stale
menu and a withheld finding give the same request for a fresh review.
Detailed guidance binds the menu and proposal. Even an approval renewal
with unchanged visible facts invalidates earlier detailed guidance.
If either call throws, withhold the message. An accepted proposal has
no refusal to explain. Always use `checkBuildAction` to check acceptance.

To [refresh a saved answer](../../docs/build-refresh.md), use [build-refresh.mjs](build-refresh.mjs).
At acceptance, call `bookmarkBuildAnswer(previous, explanation, left, right, expected, grant, lookup)`.
Keep the returned bookmark under host control alongside the original inputs.
The first two arguments are the canonical answer and explanation bytes.

When a reviewer returns, call `refreshBuildAnswer(previous, explanation, left, right, expected, bookmark, authority, lookup)`.
The host supplies two synchronous readers. `authority()` returns the active context digest,
generation, journal permission and projection grant. `lookup(permission)` checks the permitted
target against the live worker and returns the projection. A refresh reads authority twice and
consults the worker at most once. Assign a new generation for every change, even a restoration.

Only `current` and `replaced` carry a checked answer. A newer revision can produce the same
finding. For every other status, keep the earlier answer historical and withhold a current
finding. A peer calls `verifyBuildRefresh(bytes, ...refreshArguments)` using its own
trusted inputs and readers. This repeats the check, so an old packet may no longer verify.

When a separate process owns SQLite, use the [local worker](../../docs/build-worker.md).
In [build-worker.mjs](build-worker.mjs), `buildWorkerChannel(path, timeoutMs)` creates an
exchange for a host-selected Unix socket. Call
`await refreshBuildFromWorker(previous, explanation, left, right, expected, bookmark, authority, exchange)`.
The original inputs and synchronous authority reader are the same as above.
`await verifyBuildFromWorker(bytes, ...workerArguments)` repeats the entire check, including
a new request if permitted. Each request carries the digest of the opening decision and a
fresh nonce. The reader reconstructs the projection from the returned positions and checks
its digest against the independent grant. An earlier worker response cannot answer a new request.

Use an absolute path of at most 103 UTF-8 bytes under a dedicated directory owned by the
current user with mode `0700`. Keep the directory, its ancestors and the socket under host
control. Filesystem checks and request digests cannot authenticate a process running under
the same account. Each exchange has a 512-byte limit in either direction and a socket
deadline of 3,000 ms by default (1–30,000 ms). A custom exchange must enforce its own
deadline. If the connection fails, the reader checks authority again and withholds the
finding. Also withhold on rejected promises. Never substitute a cached answer.

A [build review](../../docs/build-review.md) checks two ordered lists of GitHub captures against a trusted context. Use [the Node.js reader](build-review.mjs) to verify the exact Python report and recover the evidence history counts for one attempt.

Use [gap analysis](../../docs/journal-gaps.md) to check a comparison when the event records are complete but some save boundaries are missing. The [reader](journal-gaps.mjs) computes the allowed histories locally.

A [journal comparison](../../docs/journal-comparison.md) checks two saved reviewer histories with independent pins. It distinguishes a difference in recorded evidence from a difference in verdicts.

Use the [watch reader](watch.md) to keep several answers and their evidence up to date as a receiver publishes corrections.

For a reviewer who already has a previous publication, use the [journal reader and writer](journal.md). A reviewer with an exact event cache can check new group boundaries without receiving the evidence text again.

For messages received in groups, the [visibility reader](visibility.md) checks a Python or Node.js report against the recipient's transaction log. It distinguishes recorded conflicts, hypothetical ones and gaps in the record.

To check whether an ordinary question changed between snapshots, see the [independent Node.js change reader](changes.md). It supports both a trusted arrival order and the exact set of possible writer orders within the documented limits.

A single JavaScript agent can publish observations to a Python replica. Node.js 22+ and its built-in modules are sufficient. The trusted host supplies the pinned `policy` ID, one declared `agent` and the **complete** `sources` mapping from the same Python policy. Include all agents, even if this process writes for only one. Binary frames use their sorted indexes. The writer pins a copy of the selected indexes and permissions at construction and cannot verify the mapping from the policy ID alone.

Run this from the repository root. It sends an initial claim, withdraws it, and sends only the correction and replacement in the second packet.

```sh
export PYTHONPATH=src
export WIRE_DOC="$(printf 'wire 1 check\nsource ci tests.pass\n')"
export CONFIG="$(python3 -c '
import json, os, premisewire as pw
policy, _ = pw.parse(os.environ["WIRE_DOC"])
print(json.dumps(dict(policy=pw.policy_id(policy), agent="ci", sources=policy.sources)))
')"
node --input-type=module <<'JS' | python3 -c '
import os, sys, premisewire as pw
policy, events = pw.parse(os.environ["WIRE_DOC"])
for line in sys.stdin:
    events = pw.load_packet(policy, events, line, writers={"ci"})
    print(pw.evaluate(policy, events, "tests.pass")["status"])
'
import { Writer } from './integrations/node/writer.mjs';
const ci = new Writer(JSON.parse(process.env.CONFIG));
const first = ci.assert('tests.pass', 'Suite passed');
console.log(JSON.stringify(ci.packet()));
const checkpoint = ci.cursor();
ci.retract(first, 'Stale build');
ci.assert('!tests.pass', 'Current build failed');
console.log(JSON.stringify(ci.packet(checkpoint)));
JS
```

The receiver prints `supported`, then `refuted`. In production use a checkpoint acknowledged by the receiver, limited to this source. The sender digest covers only this writer's history. A merged replica that includes other sources has its own digest.

## Binary transfer

`ci.binary()` returns a Node `Buffer` containing one PWB1 frame. Pass an acknowledged cursor to `ci.binary(checkpoint)` to send just the suffix. Use a byte-preserving transport with a frame boundary. The example below uses the environment from above and sends one independent snapshot to a fresh receiver.

```sh
node --input-type=module <<'JS' | python3 -c '
import os, sys, premisewire as pw
policy, events = pw.parse(os.environ["WIRE_DOC"])
frame = sys.stdin.buffer.read()
events = pw.load_packet(policy, events, frame, writers={"ci"})
assert frame == pw.pack(policy, events)
print(pw.evaluate(policy, events, "tests.pass")["status"])
'
import { Writer } from './integrations/node/writer.mjs';
const ci = new Writer(JSON.parse(process.env.CONFIG));
ci.assert('tests.pass', 'Suite passed ✓');
process.stdout.write(ci.binary());
JS
```

## Ownership

Keep one active writer per source and policy. This in-memory producer starts at sequence one. Persist the full history and replay it in order before resuming a stream after a restart. Never restart the sequence under the same source and policy. The host must authenticate the sender and bind its identity to `writers` on receipt. Hashes alone cannot establish identity.

## Verify a GitHub checks comparison

A second agent can verify a `premisewire compare-github` report offline. Obtain the earlier and later fingerprints from **independently trusted** Python `capture-github` records. Reading the pins from the incoming comparison would let a sender choose its own evidence.

```sh
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyChange } from './integrations/node/verify-change.mjs';
const pin = file => JSON.parse(readFileSync(file, 'utf8')).fingerprint;
const change = verifyChange(
  readFileSync('change.json'), pin('trusted-before.json'), pin('trusted-after.json')
);
console.log(change.after.status, change.receipt_current, change.explanation);
JS
```

Pass the original compact UTF-8 JSON as bytes or text, with at most one final LF. The verifier throws on mismatched fingerprints, incompatible captures or any difference from the recomputed canonical report. It derives required-job verdicts and minimum explanations directly from pass, failure and unknown states. It compares the pinned receipts without recreating them. The host authenticates the captures and checks freshness. Even a verified result grants no release authority.

## Verify a correction across agents

A build correction can reach a coordinator through both packaging and QA. QA may have an independent reason to stand by its verdict. The coordinator still needs to see that its supporting evidence changed.

The following demo uses the [two bundled histories](../../examples/network). Run it from the checkout with PremiseWire installed. The first two commands produce trusted captures from local records. The third checks that every writer’s earlier history is a prefix of its later history and prepares the handoff.

```sh
premisewire network examples/network/before.pwn > old-network.json
premisewire network examples/network/after.pwn > new-network.json
premisewire trace examples/network/before.pwn examples/network/after.pwn > trace.json
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { verifyTrace } from './integrations/node/verify-trace.mjs';
const pin = file => JSON.parse(readFileSync(file, 'utf8')).fingerprint;
const trace = verifyTrace(
  readFileSync('trace.json'), pin('old-network.json'), pin('new-network.json')
);
console.log(trace.changed, trace.renew, trace.current);
console.log(trace.nodes.coordinator.origins, trace.nodes.coordinator.via);
JS
```

The build, release and coordinator verdicts change. QA needs a new receipt for the same verdict. The guide and support decisions stay current. The coordinator lists one origin, `build`, and two paths via `qa` and `release`. Try adding `--unavailable qa` to both the **later** capture and the trace command. QA and the coordinator appear in `trace.blocked`, with no current verdict to rely on.

Use Node.js 22+ with the original compact UTF-8 JSON as bytes or text, allowing one trailing LF. The verifier checks the two pins, network bindings, receipt hashes, unavailable dependencies, correction routes and review lists. A mismatch throws. Senders cannot supply their own trusted pins. Obtain both fingerprints independently, in order, from a trusted process that validated the paired histories.

The captures contain verdicts and hashes. They omit event text and rules, so Node cannot replay local decisions or prove that a writer preserved its earlier history. For that check, use `premisewire verify-trace trace.json --before examples/network/before.pwn --after examples/network/after.pwn` with the trusted sources and matching availability flags.

## Check a proposed correction target

A booking assistant suggests which assertion needs correction. Keep the original
request, proposal, writer and journal on the host. Use
[correction-target.mjs](correction-target.mjs) to check that the suggestion
refers to an active assertion by that writer. An explicit `null` means ask the
user for clarification. A missing proposal, foreign ID, retraction or retired
assertion throws. Neither call interprets the request or edits the journal.

```js
import { Journal } from './integrations/node/journal.mjs';
import { Writer } from './integrations/node/writer.mjs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import {
  checkCorrectionTarget, verifyCorrectionTarget,
} from './integrations/node/correction-target.mjs';

const policy = { name: 'booking', sources: { desk: ['room.booked'] }, rules: [] };
const opening = new Journal({ policy, receiver: 'office' });
const desk = new Writer({ policy: opening.policyId, sources: policy.sources, agent: 'desk' });
const id = desk.assert('room.booked', 'Room 3 booked for Tuesday');
const second = desk.assert('room.booked', 'Room 4 booked for Monday');
const third = desk.assert('room.booked', 'Room 5 booked for Thursday');
const journal = new Journal({
  policy, receiver: 'office', events: desk.packet().events,
  boundaries: [{ kind: 'commit', events: [id, second, third] }],
});
const request = 'The room should be booked for Wednesday.';
const proposal = 'desk:1';
const latest = () => ({ pin: journal.pin, writer: 'desk', generation: 1 });
const args = [journal, request, proposal, 'desk', latest];
const bytes = Buffer.from(encodeChallenge(checkCorrectionTarget(...args)));
const checked = verifyCorrectionTarget(bytes, ...args);
console.log(checked.target); // desk:1
```

Replace the demo reader with a synchronous lookup of the host's current permission.
Return exactly the three fields shown, or `null` for denial. Advance the generation
when permission changes, including after revocation and renewal. Valid generations
run from 1 through 2,147,483,647. Each check samples permission before and after
inspection. A change or denial invalidates the check.

The receiving worker must supply its own trusted inputs and reader. Send at most
512 canonical UTF-8 bytes without a final newline. Keep the packet private. The
context digest binds the exact request, journal pin, writer and generation.
Always check the original proposal separately. Even a verified ID can refer to
the wrong booking. Confirm the intended change with the user before acting.

## Let the writer choose an assertion

Use [correction-choices.mjs](correction-choices.mjs) when the writer needs to
see their active assertions. Reuse the booking journal, request and encoder
above. The host must grant display of **all** this writer's active assertions,
even for the short view. A single-target grant cannot authorize display.

```js
import {
  correctionChoices, verifyCorrectionChoices, answerCorrectionChoices, verifyCorrectionChoice,
} from './integrations/node/correction-choices.mjs';

const displayGrant = () => ({
  pin: journal.pin, writer: 'desk', generation: 1, scope: 'correction-choices',
});
const options = ['desk', 'short', displayGrant];
const original = Buffer.from(encodeChallenge(correctionChoices(journal, request, ...options)));
const shown = verifyCorrectionChoices(original, journal, request, ...options);
const rows = new Map(journal.events.map(row => [row.agent + ':' + row.seq, row]));
for (const id of shown.choices) {
  const row = rows.get(id);
  console.log(id, row.value, row.evidence);
}
if (shown.more) console.log('Show all');
console.log('None of these');

function review(selection) {
  const inputs = [original, journal, request, selection, ...options];
  const reply = Buffer.from(encodeChallenge(answerCorrectionChoices(...inputs)));
  return verifyCorrectionChoice(reply, ...inputs);
}
```

The short view ranks up to two IDs by shared words, breaking ties newest first.
Pass the writer's exact displayed ID, `null` to ask for clarification, or
`'all'` for **Show all** only when `shown.more` is true. For chronological order,
issue and verify a fresh menu with view `'all'`. To preserve the opening rows,
use the local expansion below. Never choose the first ID automatically.
These calls leave the journal unchanged.

Replace the demo grant with a synchronous live reader using the generation
rules above. Each call checks permission twice. Retain the original menu bytes,
request, writer, view and authenticated selection independently of the reply.
Keep packets private and use canonical UTF-8 without a newline, at most 131,072
bytes for a menu and 512 for a reply. Read labels locally after verification.

### Expand the short menu locally

When both hosts already share the current journal, they can keep the first
two rows in place and append the remaining IDs in chronological order. Use
[correction-expansion.mjs](correction-expansion.mjs) after the writer selects
**Show all** on a short menu with `more: true` (at least three active rows).

```js
import {
  expandCorrectionChoices, answerExpandedChoices, verifyExpandedChoice,
} from './integrations/node/correction-expansion.mjs';

// Each host retains the original short menu and authenticated 'all' reply bytes.
function openExpanded(more) {
  const inputs = [original, more, journal, request];
  const local = expandCorrectionChoices(...inputs, 'desk', displayGrant);
  const display = Buffer.from(encodeChallenge(local));
  // Render local.choices with local labels and keep None of these.
  return {
    choices: local.choices,
    answer(selection) {
      const reply = answerExpandedChoices(display, ...inputs, selection, 'desk', displayGrant);
      return Buffer.from(encodeChallenge(reply));
    },
    verify(reply, selection) {
      return verifyExpandedChoice(reply, display, ...inputs, selection, 'desk', displayGrant);
    },
  };
}

// Simulate an explicit Show all action and then a separate choice of Room 3.
const more = Buffer.from(encodeChallenge(review('all')));
const sender = openExpanded(more);
const reviewer = openExpanded(more);
console.log(sender.choices); // [ 'desk:3', 'desk:2', 'desk:1' ]
const finalReply = sender.answer('desk:1');
console.log(reviewer.verify(finalReply, 'desk:1').selection); // desk:1
```

Keep the display bytes local (up to 131,072 bytes). The short menu, Show all
reply and final reply each fit in 512 bytes. Each call reads live permission
four times across the two views. Supply a displayed ID or explicit `null` for
clarification. Both hosts must retain the request, writer and active stage,
authenticate each selection independently of the packets and retire completed
stages. Verification cannot establish who acted, what they saw, their intent
or whether a reply has already been used. No call edits the journal.

### Route replies to the right conversation

Two conversations with identical menus can produce the same reply. Give
each conversation its own permanent host ID. Wrap the reply at the source
of the authenticated action using [correction-submission.mjs](correction-submission.mjs).
Continuing the booking example, register the short menu once in the Python
`CorrectionQueue`. Send the Show all submission before the final selection.

```js
import {
  correctionSubmission, readCorrectionSubmission,
} from './integrations/node/correction-submission.mjs';

const conversation = 'booking-31';
const route = (reply, stage) =>
  Buffer.from(encodeChallenge(correctionSubmission(reply, conversation, stage)));
const showAll = route(more, 'short');
const selected = route(finalReply, 'expanded');

// Use the receiving host's independently retained conversation, stage and choice.
const action = readCorrectionSubmission(showAll, 'booking-31', 'short');
console.log(verifyCorrectionChoice(action, original, journal, request, 'all', ...options).selection);
const answer = readCorrectionSubmission(selected, 'booking-31', 'expanded');
console.log(reviewer.verify(answer, 'desk:1').selection); // desk:1
```

Use `'short'` for the short menu, including the Show all action, `'expanded'`
for the appended display and `'all'` for a chronological full menu. The ID
must match `[a-z][a-z0-9_-]{0,47}` in full. Keep submissions private, in
canonical UTF-8 without a newline, up to 1,024 bytes including the reply
of at most 512 bytes.

Reading an envelope checks its route and shape only. Authenticate the
original action separately and verify the returned bytes against the
current journal and permission. Keep the exact envelope across retries.
To record a selection once, pass the **whole submission** to the Python
queue with the independent host inputs. The JavaScript reader has no
persistent state. The queue records a review decision and leaves delivery
of any later action to the host.

### Send a correction submission as binary

Keep canonical JSON as the default. If both hosts agree on PWS1 and
the private channel preserves message boundaries, use
[correction-frame.mjs](correction-frame.mjs) to send one binary frame
per submission. Continuing the booking example, send both actions in
order and unpack each with the receiver's independently held route.

```js
import {
  packCorrectionSubmission, unpackCorrectionSubmission,
} from './integrations/node/correction-frame.mjs';

const openFrame = packCorrectionSubmission(showAll, conversation, 'short');
const answerFrame = packCorrectionSubmission(selected, conversation, 'expanded');
const openingJSON = unpackCorrectionSubmission(openFrame, 'booking-31', 'short');
const answerJSON = unpackCorrectionSubmission(answerFrame, 'booking-31', 'expanded');
const opened = readCorrectionSubmission(openingJSON, 'booking-31', 'short');
verifyCorrectionChoice(opened, original, journal, request, 'all', ...options);
const choice = readCorrectionSubmission(answerJSON, 'booking-31', 'expanded');
console.log(openFrame.length, answerFrame.length); // 49 55
console.log(reviewer.verify(choice, 'desk:1').selection); // desk:1
```

Both functions accept a Buffer or Uint8Array and return a fresh Buffer.
PWS1 frames span 40–137 bytes. Decoding restores the original canonical
envelope byte for byte. Reject invalid frames without trying another
format. A different selection or digest can still have a valid encoding.
Authenticate the exact message and original action separately. Verify
the choice against current permission before using it. A Python host
can submit the restored envelope to the [local queue](../../docs/correction-queue.md).

### Verify an approved correction after restart

Use `verifyCorrectionChange(data, before, after, edit, reviewId, generation)`
from [correction-edit.mjs](correction-edit.mjs) to check how one publication
changed the answer. Supply the canonical Python change bytes (up to 1,024
bytes), two independently trusted `Journal` snapshots and the original
approved edit. Include only the fields `conversation`, `sequence`,
`stage`, `writer`, `target`, `request`, `replacement` and `evidence`. Retain
the queue identity from Python's `correction_queue_id(queue)` and the write
grant generation alongside that intent.

The verifier requires a single commit withdrawing the selected assertion.
A non-null replacement must reverse that same claim in the same commit.
Read `prior` and `status` from the returned packet. Independent evidence
can keep the old answer supported or leave a conflict. Verification covers
the supplied history only. The host still checks current permissions and
freshness before showing an answer or acting on it.

### Show the current answer after a correction

Use `renderCorrectionAnswer(data, before, after, current, edit, reviewId, generation, latest)`
from [correction-answer.mjs](correction-answer.mjs). Keep the original
change bytes, journals, intent, queue ID and write generation. Supply a
checked `current` journal containing the exact `after` publication. The
result shows the current verdict and counts each active report for and
against the claim. A later publication adds a separate line for the
verdict at correction time. Evidence text stays in the journal.

The host's synchronous `latest()` reader must independently authorize
the goal and both publications. Return exactly `{scope: 'correction-answer',
receiver, goal, after, pin, generation}`. Here `after` is the original
closing pin, `pin` is the latest authorized pin and `generation` is the
current display grant number (1–2,147,483,647). Change it when granting
access again. Both reads must agree. If an update was missed, suppress
the old display, refresh the journal and check permission again.

`correctionAnswer` accepts the same arguments and returns a structured
answer. Pass a peer's canonical answer bytes (up to 1,024 bytes) before
those arguments to `verifyCorrectionAnswer`. It checks the current
authorization and recomputes every field, even when the verdict still
matches. Keep these packets private and recheck before each display.

### Verify a correction group

Use `verifyCorrectionGroup(bytes, approvals, current, latest)` from
[correction-group.mjs](correction-group.mjs). Supply an independently
ordered array of 1–32 distinct approvals. Each is a plain object with
exactly `data`, `before`, `after`, `edit`, `reviewId` and `generation` as
for a single correction. Use the checked local journal for `current`.

The host's synchronous `latest()` must return the complete
[group permission snapshot](../../docs/correction-group.md#supply-a-coherent-permission-check).
The verifier checks it before and after recomputing all rows. A mismatch
throws `Current correction group unavailable.` and withholds every row.
Use `Buffer` or `Uint8Array` for canonical UTF-8 packet bytes up to 32,768
bytes. The returned object contains the ordered verified `answers` and
their shared publication pin. See the [peer replay](../../experiments/correction_group/peer.mjs).

### Verify a correction panel

Use `verifyCorrectionPanel(bytes, sections, current, latest, resolve)`
from [correction-panel.mjs](correction-panel.mjs) for a dashboard with
[independent sections](../../docs/correction-panel.md). Supply a plain
array of nonempty arrays of distinct approval digests, 1–32 in total.
The local host decides the layout and supplies the same checked journal
and canonical group bytes as above. Never derive permissions from the packet.

The synchronous `latest()` callback returns an ordinary group grant for
exactly the complete sections selected by the host, flattened in their
original order. Only those digests reach `resolve(digest)`, which returns
one local approval object in the form used by `verifyCorrectionGroup`.
Keep all inputs stable through the call. Verification checks the grant
before resolution and twice more during group verification. On failure,
suppress the whole result. A fresh request needs a fresh authorization.

The [peer example](../../experiments/correction_panel/peer.mjs) rebuilds
the local decision and checks the exact packet. Access to the underlying
journal and evidence requires separate authorization.

### Confirm a report name

Use [report-menu.mjs](report-menu.mjs) for reports that can each be
displayed independently. The trusted host supplies an ordered plain
array of `[digest, label]` pairs as `catalog`. The current panel bytes,
journal, `latest` and `resolve` follow the panel rules above. Keep all
inputs stable through each synchronous call.

```js
import { answerReport, reportMenu } from './report-menu.mjs';
import { encodeChallenge } from './challenge.mjs';

const menu = reportMenu(question, requestId, panelBytes, current, catalog, latest, resolve);
const saved = Buffer.from(encodeChallenge(menu));
```

Send only `menu.labels` and the question to an optional selector. Get the
exact confirmed label from the person or use `null` to decline. Call
`answerReport(saved, selection, question, requestId, panelBytes, current, catalog, latest, resolve)`
with fresh evidence and permissions. A mismatch throws
`Current report unavailable.` Wait for a new confirmation on a fresh menu.
See [the protocol](../../docs/report-menu.md) and
[the independent replay](../../experiments/report_questions/peer.mjs).

### Ask a shorter question

The [short view](../../docs/report-focus.md) shares the verified full
menu's ticket. Give the person the heading with every row, a decline
control and access to all names whenever `more` is true. Keep the
original bytes, exact full names and current screen with the request.

```js
import { answerFocus, expandReport, reportFocus } from './report-focus.mjs';
import { encodeChallenge } from './challenge.mjs';

const offer = reportFocus(question, requestId, panelBytes, current, catalog, latest, resolve);
const saved = Buffer.from(encodeChallenge(offer));
const names = offer.rows.map(row =>
  [offer.prefix, row, offer.suffix].filter(Boolean).join(' '));
```

With fresh host inputs, call
`answerFocus(saved, selection, question, requestId, panelBytes, current, catalog, latest, resolve)`
with the person's exact choice from `names` or `null` for a decline.
For Show all, first use
`expandReport(saved, question, requestId, panelBytes, current, catalog, latest, resolve)`.
Display the returned menu and retain its exact canonical bytes. Use
`answerReport` with those bytes and the new selection from that full view.
On any failure withhold the display and request a fresh confirmation.

### Keep the original positions

When `offer.more` is true and the person asks for all reports, the
[append option](../../docs/report-append.md) keeps the heading and
existing rows. Pass the original `saved` and `names` from the short
view. Each call to `capture()` supplies fresh host arguments in order
from `question` through `resolve` for that same request.

```js
import { answerAppend, appendReports } from './report-append.mjs';
import { encodeChallenge } from './challenge.mjs';

function addRows(saved, names, capture) {
  const more = appendReports(saved, ...capture());
  return { extra: Buffer.from(encodeChallenge(more)), display: names.concat(more.labels) };
}

function finish(saved, extra, selection, capture) {
  return answerAppend(saved, extra, selection, ...capture());
}
```

Show only the new full names under **Other reports**. Remove the expansion
action. Keep a decline action and bind each choice to its exact
`[oneBasedSlot, fullName]` in `display`. Wait for the person to confirm
a pair or decline with `null`. Keep both byte strings in the host and
discard the screen on any failure.

## Check a proposed review step

Use [`checkFollowup`](../../docs/followup.md#nodejs) with the original trace and both independent fingerprints to check how an agent proposes to handle a previously supported decision. It verifies the trace first, then returns the prescribed step, any missing sources and whether the proposal matched. The caller chooses how to present a disagreement. No change is executed.

## Verify a delayed reply

An agent reviewed QA after a build failed. Another build passed while its answer was in transit. QA has an independent device pass, so the suggested step is still `refresh`. The receipt for the older advice is stale.

Run this read-only example from the checkout with PremiseWire installed. Here a local process holds the three trusted histories. It checks both extensions in order and supplies independent pins to the Node client. Both handoff traces start at the same baseline.

```sh
node --input-type=module <<'JS'
import { execFileSync } from 'node:child_process';
import { issueReply, verifyReply } from './integrations/node/reply.mjs';
const pw = (...args) => execFileSync('premisewire', args);
const files = ['before', 'after', 'latest'].map(name => 'examples/network/' + name + '.pwn');
const [baseline, reviewed, latest] = files;
const reviewTrace = pw('trace', baseline, reviewed);
pw('trace', reviewed, latest); // Check the intervening writer histories.
const latestTrace = pw('trace', baseline, latest);
const [a, b, c] = files.map(path => JSON.parse(pw('network', path)).fingerprint);

const node = 'qa', request = 'review-42';
const wire = JSON.stringify(issueReply(reviewTrace, a, b, node, request));
const result = verifyReply(wire, reviewTrace, latestTrace, a, b, c, node, request);
console.log(result.state, result.same_action, result.required_action); // stale true refresh
JS
```

Use a distinct request ID matching `[a-z][a-z0-9_-]{0,47}`. The receiver supplies the expected ID, node and pins from its own records. Send the compact `JSON.stringify` output of `issueReply` as UTF-8 bytes or text, with at most one trailing LF. The client checks the complete reply and both traces. A mismatch throws. An unavailable target or dependency prevents issuance. At delivery, missing evidence gives `state="blocked"` and `required_action="request"`.

Check `current` before relying on the reply. An unrelated update can change `same_snapshot` while leaving the target receipt current. The host must verify the ordered writer histories, authenticate the sender, determine availability and obtain a fresh delivery checkpoint. The pins alone cannot establish continuity or reveal unseen updates. Checking a reply neither consumes the request ID nor authorizes an action. [Review the reply format and delivery states](../../docs/reply.md).

## Verify a handoff without changing either inbox

Use `handoff.mjs` to inspect a Python sender’s `prepare_notice` message and a recipient’s saved `notice_ack` or `notice_retirement`. Pass the **inner notice and response**, each as canonical UTF-8 text or bytes with at most one trailing LF. Keep the request ID, destination and node in the host’s own record. Both traces start at the original baseline.

```js
import { verifyNotice, verifyAcknowledgement, verifyRetirement } from './integrations/node/handoff.mjs';

const delivery = verifyNotice(
  noticeWire, reviewTraceWire, latestTraceWire, beforePin, reviewedPin, latestPin,
  node, request, destination
);
console.log(delivery.state, delivery.required_action);

const pins = [reviewTraceWire, beforePin, reviewedPin, node, request, destination];
if (expectedOutcome === 'acknowledged') {
  verifyAcknowledgement(responseWire, ...pins);
} else if (expectedOutcome === 'retired') {
  verifyRetirement(responseWire, ...pins);
} else {
  throw new Error('Choose the expected terminal response');
}
```

`verifyNotice` returns the same delivery check as `verifyReply`. An exact message can still be stale or blocked at the recipient. An acknowledgement states that the recipient committed the effect. A retirement states that the recipient replaced the pending request before it took effect. `verifyAcknowledgement` and `verifyRetirement` each return `true` only for the expected response bound to the original review, even after a later correction. They reject each other’s messages. All three checks throw on a mismatched message or pin.

Authenticate the sender and recipient separately. Anyone with the review and destination can calculate the ID. The host supplies independent pins, verifies every writer’s history from baseline through review to the latest checkpoint, and determines availability. The recipient must check freshness and persist its local effect and deduplication record in one transaction. Keep the record for as long as retries can arrive. A sender should persist its obligation until it receives an authenticated acknowledgement or retirement. Keep these outcomes distinct in the sender’s records. The Node checks write nothing, issue no messages and cannot prove that another service committed an effect.

## Check the recipient’s writer histories

Before accepting a notice, compare two independently authenticated `premisewire/checkpoint/1` packets from Python’s `issue_checkpoint`. The authority supplies a minimum history. The recipient supplies its own current checkpoint for the same node and scope. The host chooses both sources, the registered target and the required scope. Pass canonical UTF-8 bytes or text up to 256 KiB per packet, with at most one trailing LF.

```js
import { checkCheckpoint } from './integrations/node/checkpoint.mjs';

// localChains holds each writer’s ordered event hashes at the local checkpoint.
const gate = checkCheckpoint(
  authorityWire, localWire, 'qa', 'dependencies',
  (name, writer, sequence) => localChains.get(name).get(writer)[sequence - 1]
);
console.log(gate.state, gate.behind, gate.fork, gate.unavailable);
```

| Scope | Required match |
| --- | --- |
| `inputs` | Writer prefixes for every writer permitted to affect the target or an upstream decision |
| `dependencies` | All writer prefixes on the target and its upstream nodes |
| `network` | All writer prefixes in the network |
| `snapshot` | Exact network fingerprint, including availability |

For a longer local history, `prefixAt(name, writer, sequence)` must synchronously return the recipient’s lowercase SHA-256 digest at that one-based writer position. Read it from the same trusted local history that produced `localWire`. A differing digest gives `fork`. A missing or malformed proof throws. Empty authority histories, equal positions and snapshot checks need no callback.

The host must validate the network, policy and complete writer set used for the local packet. This reader can compare two sets but cannot detect shared omissions. A `ready` result covers only the supplied authority checkpoint. Later corrections can still arrive. Check the notice against the same local state and persist the verified effect once within a transaction. This comparator neither reads the underlying logs nor changes an inbox.

### Remember ordered authority observations

For an ordered request the trusted issuer supplies an integer `epoch` from 1 through `Number.MAX_SAFE_INTEGER` in the authority packet. Keep the local packet unnumbered. Choose the mode from the host’s registration. Call the ordinary comparator with five arguments, or pass a sixth argument for ordered checks. Use `null` only on the first observation.

```js
// Within the host's transaction, read the highest pair saved for the whole replacement chain.
const highest = readHighest(originalRequest); // null or { epoch, checkpoint }
const gate = checkCheckpoint(authorityWire, localWire, node, scope, prefixAt, highest);
if (highest === null || gate.epoch > highest.epoch) {
  saveHighest(originalRequest, { epoch: gate.epoch, checkpoint: gate.checkpoint });
}
```

The host must serialize this check with receipt and persist a higher pair even when delivery is held. An older packet returns `state="older"` and keeps its comparison details. `minimum_epoch` reports the greatest epoch observed, while `checkpoint` always hashes the incoming authority packet, including its epoch. Keep the saved pair intact on older attempts. A different digest at the saved epoch throws. When replacing a pending ordered request, bind it to the same original request in the same transaction. A delayed check against a retired ID must still advance the shared pair. These checks prevent a return to an earlier observation and cannot reveal a correction the host has yet to receive.

## Verify an authority’s saved decision

Use `verifyAcceptance` to inspect the decision at the moment the authority recorded it. A later correction may make that decision unsuitable for a new action. Supply the **acceptance-time** trace and fingerprint even if the archive receives the record much later.

```js
import { verifyAcceptance, verifyAcceptanceAck } from './integrations/node/acceptance.mjs';

const trusted = [
  reviewTraceWire, acceptedTraceWire, beforePin, reviewedPin, acceptedPin,
  node, request, authority, destination, revision
];
const delivery = verifyAcceptance(recordWire, ...trusted);
console.log(delivery.required_action, delivery.latest_snapshot);
verifyAcceptanceAck(ackWire, ...trusted);
```

Pass canonical UTF-8 text or bytes with at most one final LF. Both traces start at the same baseline. The host verifies that each writer’s log extends from baseline through review to acceptance and supplies the three independent fingerprints, expected route and positive safe integer revision from the authority’s transaction. Authenticate the authority and archive separately. The ID is reproducible from the trusted inputs.

`verifyAcceptance` returns a delivery check only when the reply was current at that revision. `verifyAcceptanceAck` checks the same history and returns `true` for the matching archive acknowledgement. Both throw on a mismatch, stale receipt or unavailable dependency at acceptance. These checks are read-only. The archive must still persist the record and deduplicate retries before acknowledging. A matching message alone cannot establish that a transaction committed or that the decision remains current today.

## Check whether an archived decision still applies

Use `assessAcceptance` when a recipient needs both the historical answer and a fresh assessment. Reuse the `trusted` acceptance arguments above and add a trace from the **same baseline** to the latest publication, its trusted fingerprint and its revision.

```js
import { assessAcceptance } from './integrations/node/temporal.mjs';

const report = assessAcceptance(recordWire, ...trusted, latestTraceWire, latestPin, latestRevision);
console.log(report.at_acceptance.decision, report.now.decision);

const offline = assessAcceptance(recordWire, ...trusted, null, null, null);
console.log(offline.now.availability, offline.now.decision); // authority_unreachable wait
```

The host must authenticate the authority and verify **each writer’s ordered history** from baseline to review, review to acceptance and acceptance to latest. Three traces sharing a baseline cannot prove that the latest history extends the accepted one. The latest revision must be a safe integer at least as large as the acceptance revision. An equal revision requires the same fingerprint. Pass three explicit nulls only when the authority is unreachable. The reader still verifies the historical record in that case.

| Current evidence | `now.decision` |
| --- | --- |
| Supported by the exact accepted evidence | `rely` |
| Supported with different evidence | `refresh` |
| Refuted, conflicting or unknown | `reject` |
| A required source is missing or the authority is unreachable | `wait` |

On missing inputs, `now.missing` names the unavailable dependencies. If the authority is unreachable, it is empty. Both cases return `same_evidence: null`. This read-only comparison covers the supplied publication. A later correction can still arrive before an external action.

## Present a current claim alongside an agent’s proposal

`presentAcceptance` takes the same fourteen inputs as `assessAcceptance` and one optional proposal. It verifies the archive and latest publication first. Use the host-selected route, revision and independent pins described above. Continue to check continuity between the four histories.

```js
import { presentAcceptance } from './integrations/node/brief.mjs';

const inputs = [recordWire, ...trusted, latestTraceWire, latestPin, latestRevision];
const brief = presentAcceptance(...inputs, proposalWire);
console.log(brief.claim.decision, brief.explanation);
console.log(brief.comparison.outcome, brief.comparison.differences);
```

Render `brief.claim` and `brief.explanation` regardless of the comparison. The claim refers to `now`. Its citation binds the accepted record and the complete assessment, including the latest revision. Even when the snapshot stays identical, a new revision changes the citation. For an unreachable authority, supply three explicit nulls for the latest inputs. The checked decision then says `wait` and has a null revision.

Omit the proposal or pass `null` for `absent`. Node accepts a proposal as canonical UTF-8 text or bytes up to 512 bytes, including an optional final LF. For example, `JSON.stringify(brief.claim)` produces the canonical text. Python’s `present_acceptance` also accepts a dictionary. A well-formed proposal yields `matched` or `mismatch` with the sorted names of any differing fields. A malformed proposal yields `invalid`. The service never echoes proposal values. Invalid trusted inputs still throw. A match covers the structured fields only and cannot establish the truth of accompanying prose.

## Settle a release challenge

Use Node.js 22+ from the repository root. This example runs the observer, sender and receiver together. For transport, use canonical JSON strings or UTF-8 bytes for `answerChallenge` and `verifyChallenge`. Decode binary first with `unpackChallenge`, then use `encodeChallenge` to produce the canonical string. Keep the earlier capture, the original proposal and the trusted pins separate from the messages you receive.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  challengeSeal, planChallenge, answerChallenge, verifyChallenge,
  encodeChallenge, packChallenge, unpackChallenge,
} from './integrations/node/challenge.mjs';

const load = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
const before = load('before');
const after = load('after');
const caseId = 'parcel';
const claim = { receipt_current: true };
const expected = challengeSeal(before, after, caseId, Object.keys(claim));
const latest = after.fingerprint;
const requestBytes = packChallenge(planChallenge(before, after, caseId, claim));
const request = encodeChallenge(unpackChallenge(requestBytes));
const replyBytes = packChallenge(answerChallenge(before, after, request));

const reply = unpackChallenge(replyBytes);
assert.deepEqual(reply.rows, []);
const result = verifyChallenge(before, request, encodeChallenge(reply), {
  caseId, claim, expected, latest,
});
assert.equal(result.outcome, 'correct');
assert.deepEqual(result.answer, { receipt_current: false });
```

The receiver never reads `after`. Get `expected` through a trusted channel and pass an independently observed `latest` fingerprint or explicit `null`. A different fingerprint or unavailable observation withholds the answer. Both the seal and the latest fingerprint need external authentication. See [the operator guide](../../docs/challenge.md) and [wire examples](../../docs/challenge-wire.md#interoperability-example).

## Recheck a late reply

Run from the repository root with Node.js 22 or later. This example uses the installed `premisewire` CLI only to load the synthetic pilot. All proof and verification work runs in Node.js. A real receiver gets the original capture, the two original messages, the refresh, and its own proposal, seals and trusted reader.

```js
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import {
  challengeSeal, planChallenge, answerChallenge, encodeChallenge,
  refreshSeal, refreshChallenge, packRefresh, unpackRefresh, verifyRefresh,
} from './integrations/node/challenge.mjs';

const { cases } = JSON.parse(execFileSync('premisewire', ['pilot', 'demo'], { encoding: 'utf8' }));
const caseId = 'run-01-1';
const { before: a, after: b } = cases.find(x => x.id === caseId);
const { after: c } = cases.find(x => x.id === 'run-01-2');
const claim = { status: 'unknown', receipt_current: true };
const expected = challengeSeal(a, b, caseId, Object.keys(claim));
const renewal = refreshSeal(a, b, c, caseId, Object.keys(claim));
const request = encodeChallenge(planChallenge(a, b, caseId, claim));
const reply = encodeChallenge(answerChallenge(a, b, request));
const bytes = packRefresh(refreshChallenge(a, b, c, request));
const packet = encodeChallenge(unpackRefresh(bytes));

let head = c.fingerprint;
const read = () => head;
const options = { caseId, claim, expected, renewal, opened: read(), latest: read };
const result = verifyRefresh(a, request, reply, packet, options);
assert.deepEqual(result.changed_fields, ['status']);
assert.deepEqual(result.differences, ['receipt_current']);
assert.deepEqual(result.exchange.request, planChallenge(a, c, caseId, claim));

head = null;
const withheld = verifyRefresh(a, request, reply, packet, options);
assert.equal(withheld.outcome, 'unavailable');
assert.equal(withheld.exchange, null);
```

`latest` can be a synchronous callback or a recorded final fingerprint. The callback runs once after the proof checks. Use an explicit `null` when the source is unavailable. Never trust pins extracted from incoming messages. Only a verified `exchange` can become the basis for a later refresh. See [the operational limits](../../docs/refresh.md#observe-the-head-twice) and [wire example](../../docs/refresh-wire.md#test-vector).

## Confirm the selected release fields

Run from the checkout. The host compares a proposed read with the caller's independent choice before retrieving evidence. Use a trusted case, baseline, grant and final observation. The sample uses the repository's fixtures for all observations.

```js
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { scopeRequest } from './integrations/node/scope.mjs';
import { resolveConfirmedScope } from './integrations/node/scope-confirm.mjs';

const fixture = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
const baseline = fixture('before').fingerprint;
const wire = encodeChallenge(scopeRequest('parcel', baseline, 'receipt'));
const response = resolveConfirmedScope(wire, {
  caseId: 'parcel', baseline, confirmed: 'receipt', grant: 'both',
  load: () => [fixture('before'), fixture('after')],
  latest: () => fixture('after').fingerprint,
});
assert.equal(response.outcome, 'answered');
assert.deepEqual(response.answer, { receipt_current: false });
```

A different confirmation throws even if both choices are permitted. A matching confirmation cannot expand the grant. See the [field selection guide](../../docs/scope.md) for outcomes and wire limits.

## Combine three judgments

Run from the checkout. `proposeScope` requires the three judgments as plain data. It returns a standard scope request. The caller supplies an independent selection and the host keeps control of its grant and current observation.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { proposeScope } from './integrations/node/intent.mjs';
import { resolveConfirmedScope } from './integrations/node/scope-confirm.mjs';

const snapshot = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
const baseline = snapshot('before').fingerprint;
const request = proposeScope('parcel', baseline, {
  status: 'yes', receipt: 'no', clarify: 'no',
});
const response = resolveConfirmedScope(encodeChallenge(request), {
  caseId: 'parcel', baseline, confirmed: 'status', grant: 'both',
  load: () => [snapshot('before'), snapshot('after')],
  latest: () => snapshot('after').fingerprint,
});
assert.deepEqual(response.answer, { status: 'unknown' });
```

Any `unsure` judgment proposes clarification. See the [decision table and CLI walkthrough](../../docs/intent.md).

## Ask one follow-up

Run from the checkout. A reviewer changes the request from a verdict to checking the earlier receipt. The host binds the question to both observed fingerprints and a unique turn, then checks the current confirmation and grant before reading the captures.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { openClarification, clarificationReply } from './integrations/node/clarify.mjs';

const capture = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
const turn = openClarification({
  caseId: 'parcel', turn: 'review-42',
  baseline: capture('before').fingerprint,
  observed: capture('after').fingerprint,
  anchor: 'status', mode: 'focused',
});
const question = encodeChallenge(turn.question);
const reply = encodeChallenge(clarificationReply(question, 'switch'));
const result = turn.finish(reply, {
  state: 'active', confirmed: 'receipt', grant: 'both',
  load: () => [capture('before'), capture('after')],
  latest: () => capture('after').fingerprint,
});
assert.deepEqual(result, { outcome: 'answered', answer: { receipt_current: false } });
assert.throws(() => turn.finish(reply, {}));
```

A handle allows one call even when that call fails. Keep the original handle in one process and never reuse the turn ID. The [host guide](../../docs/clarify.md) covers cancellations, stale observations, distribution limits and the CLI reply format.

## Finish a shared clarification

A Python authority can issue one question for two local workers. Both can submit a reply. Only the worker that commits the claim can consult evidence. The worker stores the outcome and returns the answer after the final transaction commits.

Run this from the checkout with Python 3.11+ and Node.js with `node:sqlite`. This example was tested on Node.js 22.18 and 26.5. The temporary directory holds the shared database. The Python process exits before Node.js loads the reply.

```js
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { clarificationReply } from './integrations/node/clarify.mjs';
import { finishTurn } from './integrations/node/turns.mjs';

const dir = mkdtempSync(join(tmpdir(), 'turn-demo-'));
const path = join(dir, 'desk.db');
try {
  const question = execFileSync('python3', ['-c', `
import json, sys, time
from pathlib import Path
from premisewire import canonical
from premisewire.turns import TurnStore

def pin(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())["fingerprint"]

store = TurnStore.create(Path(sys.argv[1]))
print(canonical(store.issue(
    session="desk", turn="review-42", case_id="parcel", anchor="status", mode="focused",
    baseline=pin("before"), observed=pin("after"), grant="both",
    expires_at=time.time_ns() // 1_000_000 + 60_000,
)))
`, path], { env: { ...process.env, PYTHONPATH: 'src' } });

  const capture = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
  const host = {
    session: 'desk', turn: 'review-42', confirmed: 'receipt',
    wire: encodeChallenge(clarificationReply(question, 'switch')),
    load: () => [capture('before'), capture('after')],
    latest: () => capture('after').fingerprint,
  };
  assert.deepEqual(finishTurn(path, host), {
    outcome: 'answered', answer: { receipt_current: false },
  });
  assert.throws(() => finishTurn(path, host), /already consumed/);
} finally {
  rmSync(dir, { recursive: true, force: true });
}
```

Use an existing trusted local database with a stable path. The host authenticates the session, selects the turn and supplies `confirmed` independently of the incoming `wire`. The store controls the grant. The optional synchronous `clock` returns Unix milliseconds and defaults to `Date.now`. Reserve the synchronous worker for a process that can wait on local reads and SQLite locks.

A worker failure after claiming can leave a turn closed with no answer. A retry cannot recover the answer or repeat the read. Inspect the turn with the [Python authority](../../docs/turns.md) and ask a fresh question if still needed.

## Finish a revision-tracked turn

Use `finishTrackedTurn(path, host)` when the [Python authority](../../docs/tracked.md) has created a v2 store and published evidence revisions for the case. `finishTurn` accepts v1 stores only. Each worker rejects the other store version before claiming. The question and reply stay identical to the [single-turn protocol](../../docs/clarify.md).

The example below runs from the checkout with the same prerequisites as the shared clarification example. The observer publishes an outage and then restores the very same fingerprint. The final reader still sees that fingerprint. The worker withholds the answer because the turn was issued at an earlier revision.

```js
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { clarificationReply } from './integrations/node/clarify.mjs';
import { finishTrackedTurn } from './integrations/node/turns.mjs';

const dir = mkdtempSync(join(tmpdir(), 'tracked-demo-'));
const path = join(dir, 'desk.db');
const authority = action => execFileSync('python3', ['-c', `
import json, sys, time
from pathlib import Path
from premisewire import canonical
from premisewire.tracked import TrackedTurnStore

def pin(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())["fingerprint"]

path, action = sys.argv[1:]
if action == "issue":
    store = TrackedTurnStore.create(path)
    store.publish(case_id="parcel", revision=7, fingerprint=pin("after"))
    print(canonical(store.issue(
        session="desk", turn="review-7", case_id="parcel", anchor="status", mode="focused",
        baseline=pin("before"), observed=pin("after"), revision=7,
        grant="receipt", expires_at=time.time_ns() // 1_000_000 + 60_000,
    )))
else:
    store = TrackedTurnStore(path)
    store.publish(case_id="parcel", revision=8, fingerprint=None)
    store.publish(case_id="parcel", revision=9, fingerprint=pin("after"))
`, path, action], { env: { ...process.env, PYTHONPATH: 'src' } });

try {
  const capture = name => JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8'));
  const question = authority('issue');
  const result = finishTrackedTurn(path, {
    session: 'desk', turn: 'review-7', confirmed: 'receipt',
    wire: encodeChallenge(clarificationReply(question, 'switch')),
    load: () => [capture('before'), capture('after')],
    latest() {
      const observed = capture('after').fingerprint;
      authority('restore');
      return observed;
    },
  });
  assert.deepEqual(result, { outcome: 'superseded', answer: null });
} finally {
  rmSync(dir, { recursive: true, force: true });
}
```

The worker checks the case revision when claiming the turn and again in the transaction that would commit an answer. A newer publication already present at claim time consumes the turn without inspecting the reply or opening evidence. A published outage returns `unavailable`. A newer fingerprint publication returns `superseded`, including when the content matches again. Updates for other cases leave this binding unchanged. Keep supplying the independent `latest` reader. The store cannot catch changes that neither the reader nor the observer sees, or withdraw an answer that committed first.

## Verify a run history

A Node.js collector can build the same feed as Python. A receiver checks canonical bytes against a separately trusted digest. Run this example from the checkout with Node.js 22 or later. The fixed digest covers the two checked-in fixtures in order.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { buildRunFeed, verifyRunFeed } from './integrations/node/observer.mjs';

const caseId = 'parcel';
const expected = '3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377';
const samples = ['before', 'after'].map(name =>
  JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8')));
const wire = encodeChallenge(buildRunFeed({ caseId, samples }));
const head = verifyRunFeed(wire, { caseId, expected });
assert.deepEqual(head, { case: caseId, revision: 2,
  fingerprint: samples[1].fingerprint, digest: expected });
```

Use `encodeChallenge` to preserve canonical key order even for job names like `10` and `2`. Use `null` for a recorded outage after the opening capture. Only a trusted collector may decide which sample comes next. `verifyRunFeed` returns the last observation **in this packet**. To decide whether that observation is current, send the wire and independent digest to the [stateful Python observer](../../docs/observer.md). Use [finishTrackedTurn](#finish-a-revision-tracked-turn) against that database.

## Exchange changed job rows

Use [run-patch.mjs](run-patch.mjs) with a trusted acknowledgement to send only changed jobs while preserving workflow changes, reruns and outages. `buildRunPatch(feed, { since })` returns the update. `restoreRunPatch(patch, { base, caseId, expected })` returns the verified full history. `inspectRunPatch` takes the same arguments and reports every observation since the acknowledgement. Both readers require a separately authorized target digest.

[Run Python and Node on the same transfer](../../docs/run-patch.md#use-python-or-nodejs) and [compare bytes and timing](../../experiments/renewals/COST.md). A restored history does not give permission to reuse a report.

## Check the interval since a reviewer saw a pass

Call [reviewInterval](review-interval.mjs) with a complete feed and independent `{ caseId, expected, opening, grant }`. It returns separate answers for the latest required checks, continuity since a passing observation and equality of the receipts at either end. A recovered failure changes the second answer even after the job passes again. [Run the same example in Node.js, Python and the CLI](../../docs/review-interval.md).

Use [intervalWire and verifyIntervalWire](interval-claims.mjs) to exchange a standalone program for the same historical interval. The verifier requires the original bytes and independently authorized history. Query only the returned local copy. [Try the recovery rule](../../docs/review-interval.md#send-an-executable-statement-to-another-agent).

## Apply the same approved rules as a Python service

[interval-policy.mjs](interval-policy.mjs) reads a bounded PremiseWire rule file in Node.js. Supply the trusted policy digest, goal, evidence pins and current grant separately. A receiver can verify JSON, a program or a 32-byte stamp. Use the returned local decision. [Check a policy update across Python and Node.js](../../docs/interval-policy.md).

## Send and restore a run delta

A receiver that retains an earlier full feed can check the new observations locally. Both functions accept full messages as objects, canonical JSON strings or UTF-8 bytes. Use the exact `observer head` object for `since`. This example supplies the two fixture digests separately.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { buildRunFeed, verifyRunFeed, buildFeedDelta, restoreRunFeed } from './integrations/node/observer.mjs';

const caseId = 'parcel';
const opening = 'ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775';
const expected = '3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377';
const samples = ['before', 'after'].map(name =>
  JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8')));
const base = buildRunFeed({ caseId, samples: samples.slice(0, 1) });
const target = buildRunFeed({ caseId, samples });
const since = verifyRunFeed(encodeChallenge(base), { caseId, expected: opening });
const wire = encodeChallenge(buildFeedDelta(target, { since }));
assert.deepEqual(restoreRunFeed(wire, { base, caseId, expected }), target);
```

The example uses a stateless reader to simulate an acknowledgement. In a live exchange the receiver should acknowledge only its committed head. `NeedFullFeed` indicates an absent or short cache. Treat other errors separately and keep the accepted evidence. The restored feed is the target of this packet, which can be older than the local head. The [Python authority](../../docs/feed-delta.md) controls publication.

## Recheck an existing note

Use a separately saved opening, original baseline fingerprint, target digest, comparison grant and caller confirmation. This example reconstructs the fixture opening. The result applies only to the existing note. See [the decision table](../../docs/recheck.md#what-the-host-can-do) before integrating it.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildRunFeed, verifyRunFeed } from './integrations/node/observer.mjs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { assessReview } from './integrations/node/recheck.mjs';

const caseId = 'parcel';
const first = 'ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775';
const expected = '3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377';
const samples = ['before', 'after'].map(name =>
  JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8')));
const base = buildRunFeed({ caseId, samples: samples.slice(0, 1) });
const opening = verifyRunFeed(encodeChallenge(base), { caseId, expected: first });
const result = assessReview(buildRunFeed({ caseId, samples }), {
  baseline: '5b6e466b0ea75512d1c3e6a62343222f6ea92ed2e1f0ecf2c9511f182bd00a15',
  caseId, expected, opening, select: 'both', confirmed: 'both', grant: 'both'
});
assert.deepEqual(result, { action: 'ask', changed: ['receipt_current', 'status'], reason: 'changed' });
```

The feed may be an object, canonical JSON string or UTF-8 bytes. Use `null` for an absent confirmation. A denied or unconfirmed comparison skips validation of the feed.

## Review a queue of notes

Run the [release desk commands](../../docs/review-batch.md#run-the-same-six-checks) first. In the same shell, run `export DESK_DIR="$d"` and execute this module from the repository root with Node.js 22 or later.

```js
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { assessReviews } from './integrations/node/recheck.mjs';

const read = file => readFileSync(join(process.env.DESK_DIR, file));
const notes = JSON.parse(read('notes.json').toString('utf8'));
const rows = assessReviews(read('feed.json'), {
  caseId: 'desk',
  expected: '30417efb57300867b1e06e855593210a851c6a6ea99b6210fefde62bbf8c2beb',
  notes
});
console.log(JSON.stringify(rows));
```

Use a dense array of 1 to 256 trusted host records. Keep grants, confirmations, openings and the target digest independent of incoming evidence. Use plain data objects for both review APIs. Version 0.29 checks all own keys of options, openings and note records, including symbols and non-enumerable properties. Extra keys cause an error.

The function returns decisions in input order or throws without returning a partial queue. A mixed queue verifies the feed once and compares eligible notes only. If every note lacks permission or matching confirmation, the function skips feed verification. The example reads the files eagerly. See the [host contract](../../docs/review-batch.md#integrate-with-a-host) for the exact records and what each decision allows.

## What changed since the last display?

Use the files from [Replay R5 after R3](../../docs/review-updates.md#replay-r5-after-r3). In the same shell, run `export DESK_DIR="$d"` and execute the module below from the checkout with Node.js 22 or later.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { reviewUpdates } from './integrations/node/recheck.mjs';

const read = file => readFileSync(join(process.env.DESK_DIR, file));
const feed = read('feed.json');
const notes = JSON.parse(read('notes.json').toString('utf8'));
const caseId = 'desk';
const expected = 'ad44f0ad1d74a2515f64a0640458485d2061a1df5dffea6d6913effe9269fdf1';
const rows = reviewUpdates(feed, { caseId, expected, notes });
console.log(JSON.stringify(rows));
assert.deepEqual(rows.map(r => r.attention), ['new', 'open', 'new']);

// Simulate the host confirming that all three rows were displayed.
const shown = new Map(rows.map(r => [r.id, r.checkpoint]));
const again = notes.map(n => ({ ...n, seen: shown.get(n.id) }));
const repeat = reviewUpdates(feed, { caseId, expected, notes: again });
assert.deepEqual(repeat.map(r => r.attention), ['open', 'open', 'open']);
```

Start a lifetime with a fresh `instance` and `seen: null`. Keep the checkpoint private. Save it separately for each reviewer and only after confirming that row's display. The CLI and Python accept the same checkpoints. See [what a checkpoint proves](../../docs/review-updates.md#what-a-checkpoint-proves), especially when access is withdrawn.

## Confirm displayed rows

One Python or CLI worker prepares the queue. A Node.js worker on the same machine can confirm the subset the host has shown. Use a trusted local v2 store and Node.js with `node:sqlite` available. The example was tested on Node.js 22.18 and 26.5.

Run [Confirm one row from the terminal](../../docs/review-desk.md#confirm-one-row-from-the-terminal) first. In the same shell, run `export DESK_DIR="$d"` and execute this module from the checkout.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { confirmDisplay } from './integrations/node/review-desk.mjs';

const directory = process.env.DESK_DIR;
const shown = JSON.parse(readFileSync(join(directory, 'shown.json'), 'utf8'));
const result = confirmDisplay(join(directory, 'review.db'), {
  caseId: 'desk', reviewer: 'mira', shown
});
assert.deepEqual(result, [{ id: 'brief', outcome: 'duplicate' }]);
```

The CLI already committed this ticket. A first confirmation would return `saved`. Provide a dense array of 1 to 256 objects with only `id` and `ticket`. Use the host's authenticated reviewer and case IDs. One unknown or stale ticket rejects the entire list. See [freshness and recovery](../../docs/review-desk.md#freshness-and-recovery) before retrying a failed request. The synchronous function can wait for the SQLite writer. Run it in a worker when that wait would block other requests.

## Verify the cause of a review flag

Run this module from the checkout with Node.js 22 or later. The receiver rebuilds the first event using its own copy of the feed, both trusted digests and its own reviewer record. This example uses the checked-in fixtures and asks only for the status change.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { buildRunFeed, verifyRunFeed } from './integrations/node/observer.mjs';
import { explainReview, verifyReviewCause } from './integrations/node/review-cause.mjs';

function localState() {
  const caseId = 'parcel';
  const first = 'ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775';
  const expected = '3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377';
  const samples = ['before', 'after'].map(name =>
    JSON.parse(readFileSync('examples/rerun/' + name + '.json', 'utf8')));
  const base = buildRunFeed({ caseId, samples: samples.slice(0, 1) });
  const opening = verifyRunFeed(encodeChallenge(base), { caseId, expected: first });
  const note = {
    id: 'brief', instance: 'first', version: 1, seen: null, opening,
    baseline: opening.fingerprint, select: 'status', confirmed: 'status', grant: 'status'
  };
  return [buildRunFeed({ caseId, samples }), { caseId, expected, reviewer: 'mira', note }];
}

const wire = encodeChallenge(explainReview(...localState()));
const verified = verifyReviewCause(wire, ...localState());
assert.equal(verified.attention, 'new');
assert.deepEqual(verified.cause, {
  kind: 'change', revision: 2, fields: { status: ['refuted', 'unknown'] }
});
```

Use a [review update](#what-changed-since-the-last-display) note plus a positive safe integer `version`. Supply the last confirmed display for this reviewer as `seen`. Keep host inputs private and choose them independently of the incoming message. The verifier accepts up to 1,024 bytes of canonical JSON as a string or UTF-8 bytes, with one optional final newline. It throws on disagreement and returns a freshly computed result on success.

Only a new flag carries a cause. The first selected transition can precede a later reversal. A lost or restored observation interrupts the comparison. A change in access or confirmation takes precedence over field changes. Withheld comparisons skip the feed. A matching cause neither authenticates a sender nor confirms a display or authorizes a release.

## Verify a queue of review causes

Run this example from the checkout with Node.js 22 or later. Two reviewers have the same note ID and see the same change. Their messages still belong to different recipients. The third review has no access to the evidence.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { buildRunFeed, verifyRunFeed } from './integrations/node/observer.mjs';
import { explainReviews, verifyReviewCauses } from './integrations/node/review-cause.mjs';

function localQueue() {
  const caseId = 'parcel';
  const first = 'ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775';
  const expected = '3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377';
  const samples = ['before', 'after'].map(key =>
    JSON.parse(readFileSync('examples/rerun/' + key + '.json', 'utf8')));
  const base = buildRunFeed({ caseId, samples: samples.slice(0, 1) });
  const opening = verifyRunFeed(encodeChallenge(base), { caseId, expected: first });
  const reviews = ['mira', 'dev', 'jo'].map(reviewer => ({
    reviewer,
    note: {
      id: 'brief', instance: 'first', version: 1, seen: null, opening,
      baseline: opening.fingerprint, select: 'status', confirmed: 'status',
      grant: reviewer === 'jo' ? 'none' : 'status'
    }
  }));
  return [buildRunFeed({ caseId, samples }), { caseId, expected, reviews }];
}

const sent = explainReviews(...localQueue());
const checked = verifyReviewCauses(encodeChallenge(sent), ...localQueue());
assert.deepEqual(checked[0].cause, checked[1].cause);
assert.notEqual(checked[0].context, checked[1].context);
assert.deepEqual(checked[2].cause, { kind: 'withheld' });
const repeated = sent.with(1, sent[0]);
assert.throws(() => verifyReviewCauses(encodeChallenge(repeated), ...localQueue()));
```

Supply a dense array of 1 to 256 entries with exactly `reviewer` and `note`. Each note uses the [single cause fields](#verify-the-cause-of-a-review-flag). A reviewer can appear more than once with different note IDs. Each reviewer and note ID pair must be unique, even across instances. The host checks all entries before reading the feed, shares one verified history across eligible comparisons and skips the feed if every comparison is withheld.

The wire is a canonical JSON array of the ordinary v1 cause packets in host order. Send UTF-8 bytes or a string up to 262,144 bytes including one optional final line feed. Derive the expected membership, order, grants and prior displays independently on the receiving host. Any disagreement rejects the entire array. A valid array can be verified again while the host state is unchanged. Verification leaves displays untouched.

Keep the complete array between trusted hosts authorized for every entry. Give each reviewer only their own results. Recheck permissions before delivery.

## Ask why one review changed over MCP

The [review client](review-tool.mjs) runs one local Python server for one reviewer. With PremiseWire installed for Python 3.11+ and Node.js 22 or later, create a disposable review from the repository root.

```sh
export DESK_DIR="$(mktemp -d)"
python3 -m examples.review_tool_demo --write-case "$DESK_DIR"
```

In the same shell, run this module with `node --input-type=module`. Mira saw the failed build at revision 2. The next build passed. The handoff has no grant to inspect either field.

```js
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { openReviewTool } from './integrations/node/review-tool.mjs';

const file = name => join(process.env.DESK_DIR, name);
const tool = await openReviewTool({
  python: 'python3', caseId: 'reviewtool', reviewer: 'mira',
  expected: 'f36c4d43cd0e4d478e9966214be75956b439ac90f3cf9927220c919e07db488e',
  feed: file('feed.json'), database: file('desk.db'),
  pending: file('pending.json'), packets: file('packets.json')
});
try {
  assert.deepEqual(await tool.get('brief'), {
    id: 'brief', attention: 'new',
    cause: { kind: 'change', revision: 3, fields: { status: ['refuted', 'supported'] } }
  });
  assert.deepEqual(await tool.get('handoff'), {
    id: 'handoff', attention: 'new', cause: { kind: 'withheld' }
  });
} finally {
  await tool.close();
}
```

The trusted host authenticates the reviewer, supplies all launch options and gives the assistant only the permitted note IDs. Each ID in the pinned queue is queryable. Keep paths, tickets and the publication digest private. Use a trusted interpreter and environment. The client checks tool discovery and response shape. The Python server verifies the evidence and all pending tickets on each lookup.

Await one `get(id)` at a time. An unknown ID, a stale ticket anywhere in the queue, unavailable required evidence or a failed request rejects the promise. Treat that as unavailable and ask the host to refresh the review. A withheld result is a valid answer. No lookup confirms a display or approves a release.

## Read one value after a review change

Use [reviewDestination](review-direction.mjs) on a fresh result from [the review client](#ask-why-one-review-changed-over-mcp). The example uses the shape of a checked response. The build failed at revision 3. Its status today requires a separate check.

```js
import assert from 'node:assert/strict';
import { reviewDestination } from './integrations/node/review-direction.mjs';

const review = {
  id: 'brief', attention: 'new',
  cause: {
    kind: 'change', revision: 3,
    fields: { status: ['supported', 'refuted'], receipt_current: [true, false] }
  }
};
assert.deepEqual(reviewDestination(review, 'status'), {
  id: 'brief', field: 'status', revision: 3, after: 'refuted', now: 'unverified'
});
assert.equal(reviewDestination(review, 'receipt_current').after, false);
```

Select exactly `status` or `receipt_current`. The helper checks the entire change and returns only the selected destination, note ID, field name, event revision and `now: 'unverified'`. A missing field, malformed pair, gap, withheld comparison or review without a new change throws. The host still verifies the evidence, checks access at delivery and decides whether to request a live observation.

## Pass a review by reference

When a drafting assistant needs to place a fact in a report, give it an opaque reference to that fact. The receiving host chooses the slots independently and looks up their values again at delivery. If the host already knows the layout and no draft needs checking, call `reviewValues` directly.

From the checkout, create a disposable desk with Python 3.11+ and PremiseWire installed.

```sh
export DESK_DIR="$(mktemp -d)"
python3 -m examples.review_tool_demo --write-case "$DESK_DIR"
```

In the same shell, run this example with `node --input-type=module` and a Node.js build that provides `node:sqlite`. It checks Mira's recovery and the expiry of her original receipt.

```js
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { reviewRefs, resolveReviewRefs, reviewValues } from './integrations/node/review-refs.mjs';

const file = name => join(process.env.DESK_DIR, name);
const host = {
  caseId: 'reviewtool', reviewer: 'mira',
  expected: 'f36c4d43cd0e4d478e9966214be75956b439ac90f3cf9927220c919e07db488e',
  feed: file('feed.json'), database: file('desk.db'),
  pending: file('pending.json'), packets: file('packets.json')
};
const slots = [{ id: 'brief', field: 'status' }, { id: 'audit', field: 'receipt_current' }];
const refs = reviewRefs(slots, host);
const draft = JSON.stringify(refs);
const cells = resolveReviewRefs(draft, slots, host);
assert.deepEqual(cells, [
  { id: 'brief', field: 'status', revision: 3, after: 'supported', now: 'unverified' },
  { id: 'audit', field: 'receipt_current', revision: 2, after: false, now: 'unverified' }
]);
assert.deepEqual(cells, reviewValues(slots, host));
assert.throws(() => resolveReviewRefs(JSON.stringify([...refs].reverse()), slots, host));
```

Use 1 to 512 distinct note and field pairs in the host's chosen order. Each slot requires a change to that field at the first relevant event. A draft is a canonical JSON array of references, as a string or UTF-8 bytes, at most 32,768 bytes including one optional final line feed. Keep host paths, identity, digest, queue and tickets private. The pending file is a canonical array of 1 to 256 `{id, reviewer, ticket}` entries for the authenticated reviewer.

Each call checks the published case and every pending ticket before and after verifying the evidence. The entire draft must match the freshly issued references. A swapped reference, a stale ticket elsewhere in the queue or a permission change recorded by the host can invalidate the report. On error, withhold every cell and ask the host to refresh. These synchronous calls never confirm a display. Check permission again if delivery is delayed. A reference cannot authorize a request or establish the current build state.

## Resume a Python checkpoint

Use [resumeReviewRefs](review-checkpoint.mjs) when the drafting process has exited. The trusted host supplies the checkpoint path, the digest saved separately at creation, the ordered selection and the current desk. This POSIX example uses the disposable `DESK_DIR` from [Pass a review by reference](#pass-a-review-by-reference). Python offers two fields. The draft selects only the second.

```sh
d="$DESK_DIR"
echo '[{"id":"brief","field":"status"},{"id":"audit","field":"receipt_current"}]' > "$d/slots.json"
python3 -m premisewire observer refs "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
  --packets "$d/packets.json" --slots "$d/slots.json" > "$d/menu.json"
DRAFT_PIN="$(
  python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin)[1:]))' < "$d/menu.json" |
  python3 -m premisewire observer save-draft --offered "$d/menu.json" \
    --draft - --checkpoint "$d/paused.json"
)"
export DRAFT_PIN
```

Start a new `node --input-type=module` process in that shell. This receiver expects the receipt field. The digest of the draft and the digest of the published evidence serve separate purposes.

```js
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { resumeReviewRefs } from './integrations/node/review-checkpoint.mjs';

const file = name => join(process.env.DESK_DIR, name);
const host = {
  caseId: 'reviewtool', reviewer: 'mira',
  expected: readFileSync(file('expected.txt'), 'ascii').trim(),
  feed: file('feed.json'), database: file('desk.db'),
  pending: file('pending.json'), packets: file('packets.json')
};
const slots = [{ id: 'audit', field: 'receipt_current' }];
const cells = resumeReviewRefs(file('paused.json'), process.env.DRAFT_PIN, slots, host);
assert.deepEqual(cells, [
  { id: 'audit', field: 'receipt_current', revision: 2, after: false, now: 'unverified' }
]);
```

Keep the checkpoint in a private host directory. It must be a regular file of at most 32,768 bytes containing exactly the compact reference array without a final line feed. A symlink at the final path is rejected. Supply the lowercase SHA-256 hex digest from the save operation over a trusted channel. Deriving that digest from the resumed file would defeat the comparison. Matching bytes still require a fresh check of the whole queue. Withhold the report if the call throws. Repeating a successful read does not confirm a display or consume the draft.

## Recover a local review delivery

Use [deliveryReceipt and readDelivery](review-delivery.mjs) when a trusted host has already recorded an arrival in its local review database. The receipt answers whether that request arrived. Opening the report independently checks today's evidence and access. Neither operation changes the desk, acknowledges the arrival or confirms display.

This POSIX example uses a disposable desk from the checkout. Python records the arrival and discards the reply to simulate a lost acknowledgement. The host keeps the original case, authenticated reviewer and request ID.

```sh
export PYTHONPATH=src
export DELIVERY_DIR="$(mktemp -d)"
d="$DELIVERY_DIR"
python3 -m examples.review_tool_demo --write-case "$d"
echo '[{"id":"audit","field":"receipt_current"}]' > "$d/slots"
python3 -m premisewire observer refs "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira \
  --expected "$(cat "$d/expected.txt")" --pending "$d/pending.json" \
  --packets "$d/packets.json" --slots "$d/slots" > "$d/menu"
pin="$(python3 -m premisewire observer save-draft --offered "$d/menu" \
  --draft "$d/menu" --checkpoint "$d/paused")"
python3 -m premisewire delivery enqueue "$d/desk.db" --request report-7 \
  --case reviewtool --reviewer mira --slots "$d/slots" \
  --expected "$(cat "$d/expected.txt")" --digest "$pin" > /dev/null
python3 -m premisewire delivery deliver "$d/desk.db" --request report-7 \
  --case reviewtool --reviewer mira --checkpoint "$d/paused" --feed "$d/feed.json" \
  --pending "$d/pending.json" --packets "$d/packets.json" > /dev/null
```

In the same shell start a new `node --input-type=module` process with `node:sqlite`. The receiver recovers the original field selection and both digests from SQLite.

```js
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { deliveryReceipt, readDelivery } from './integrations/node/review-delivery.mjs';

const file = name => join(process.env.DELIVERY_DIR, name);
const route = { database: file('desk.db'), caseId: 'reviewtool', reviewer: 'mira' };
const receipt = deliveryReceipt('report-7', route);
assert.equal(receipt.format, 'premisewire/review-arrival/1');
assert.equal(receipt.request, 'report-7');
assert.match(receipt.id, /^[0-9a-f]{64}$/);
assert.throws(() => deliveryReceipt('report-7', { ...route, reviewer: 'jo' }));

const cells = readDelivery('report-7', {
  ...route, checkpoint: file('paused'), feed: file('feed.json'),
  pending: file('pending.json'), packets: file('packets.json')
});
assert.deepEqual(cells, [
  { id: 'audit', field: 'receipt_current', revision: 2, after: false, now: 'unverified' }
]);
```

Use the historical receipt only for reconciling an existing arrival. A permission change, confirmed ticket or missing checkpoint can prevent a read while the receipt remains available. Withhold every field on error. Obtain all paths, routing and identity from the trusted host. These readers rely on a private, intact local authority. They cannot authenticate a database or prove an external effect.

## Offer a review to an independent recipient

Use [offerReview, confirmReview and verifyReviewReceipt](review-exchange.mjs) to send a report between desks that issue independent tickets for the same review. The producer sends an offer ID. The recipient computes the answers locally. Both must agree on the authenticated route, the task, the request, the complete review context and the ordered selection.

Run this from the checkout with Python 3.11+ and Node.js with `node:sqlite`. Start two disposable desks with the same evidence. The Python recipient sends a fresh probe before recording the arrival and another before reading the report. The producer then withdraws the offer and checks that the recipient applied the withdrawal to the intended request. The answer stays with the recipient.

```sh
export PYTHONPATH=src
export EXCHANGE_DIR="$(mktemp -d)"
python3 -m examples.review_tool_demo --write-case "$EXCHANGE_DIR/source"
python3 -m examples.review_tool_demo --write-case "$EXCHANGE_DIR/target"
cat > "$EXCHANGE_DIR/receive.py" <<'PY'
import sys
from pathlib import Path
from premisewire import canonical
from premisewire.review_exchange import ReviewExchange

root = Path(__file__).parent / "target"
desk = ReviewExchange(root / "desk.db", case_id="reviewtool", reviewer="mira",
                      sender="builds", recipient="release", task="Review:7.2")

def confirm(probe):
    print(canonical(probe), flush=True)
    return sys.stdin.buffer.readline(4097)

inputs = dict(confirm=confirm, slots=[dict(id="audit", field="receipt_current")],
              expected=(root / "expected.txt").read_text().strip(),
              pending=root / "pending.json", packets=root / "packets.json",
              feed=root / "feed.json")
receipt = desk.accept("report-7", sys.stdin.buffer.readline(4097), encoding="a2a", **inputs)
cells = desk.read("report-7", **inputs)
assert cells[0]["after"] is False
print(canonical(receipt), flush=True)
ack = desk.withdraw("report-7", sys.stdin.buffer.readline(4097))
assert desk.receipt("report-7") == receipt
print(canonical(ack))
PY
```

In the same shell, run the producer with `node --input-type=module`. The local pipes stand in for an authenticated channel. Each process uses its own files. The artifact contains one JSON data part. The host handles the surrounding task and verifies peer identity.

```js
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import {
  offerReview, confirmReview, verifyReviewReceipt, withdrawReviewOffer, verifyReviewWithdrawal
} from './integrations/node/review-exchange.mjs';

const dir = process.env.EXCHANGE_DIR;
const file = name => join(dir, 'source', name);
const host = {
  sender: 'builds', recipient: 'release', task: 'Review:7.2',
  database: file('desk.db'), caseId: 'reviewtool', reviewer: 'mira',
  expected: readFileSync(file('expected.txt'), 'utf8').trim(),
  pending: file('pending.json'), packets: file('packets.json'), feed: file('feed.json')
};
const slots = [{ id: 'audit', field: 'receipt_current' }];
const offer = offerReview('report-7', slots, host, 'a2a');
const worker = spawn('python3', [join(dir, 'receive.py')], { stdio: ['pipe', 'pipe', 'inherit'] });
const done = once(worker, 'close');
const lines = createInterface({ input: worker.stdout })[Symbol.asyncIterator]();
const send = data => worker.stdin.write(JSON.stringify(data) + '\n');
send(offer);
for (let n = 0; n < 2; n++) {
  const probe = (await lines.next()).value;
  send(confirmReview('report-7', probe, slots, host));
}
const receipt = (await lines.next()).value;
assert.equal(verifyReviewReceipt(offer, receipt, 'a2a'), true);
send(withdrawReviewOffer(offer, 'a2a'));
worker.stdin.end();
const ack = (await lines.next()).value;
assert.equal(verifyReviewWithdrawal('report-7', offer, ack, host, 'a2a'), true);
assert.throws(() => verifyReviewWithdrawal('report-7', offer, ack, { ...host, task: 'other' }, 'a2a'));
assert.deepEqual(await done, [0, null]);
```

The default encoding `json` omits the artifact wrapper. Set the encoding independently at each end. Pass original UTF-8 bytes or text up to 4,096 bytes for each message. Ordinary JSON spacing and member order are allowed. Duplicate keys are rejected. Only pass decoded objects when the transport already enforces those checks.

Keep the original offer for lost replies. Match its receipt only after authenticating the recipient. The receipt ID is public to both peers and anyone with the offer can copy it. A matching receipt establishes no current permission. Recheck the producer for each read and withhold the report if either desk is unavailable. Changes after the producer responds can still race the local read.

If the producer must withdraw a report, call `withdrawReviewOffer(offer, 'a2a')` on the original offer saved by the trusted host. This works even when the source has changed. Send the resulting notice over the authenticated route for this request. The Python recipient applies it with `desk.withdraw("report-7", notice)`. An early notice blocks a delayed offer. A late one preserves the historical receipt and prevents new reads. It cannot undo an earlier disclosure. Never let a peer supply the producer's original offer or select a request to withdraw.

Verify the withdrawal acknowledgement against the original request, offer and trusted route. A notice delivered to the wrong task can get an acknowledgement from that task while leaving the intended report readable. `verifyReviewWithdrawal` checks the sender, recipient, task, case ID, reviewer, request ID and original offer ID. It accepts either the full host or just its five identity fields (`sender`, `recipient`, `task`, `caseId`, `reviewer`). It needs no current evidence files. The acknowledgement is a deterministic digest, so authenticate the recipient before relying on it.

To receive a report here, use the [Node.js recipient](../../docs/review-receiver.md). The Python producer example sends an A2A artifact and interrupts an open read with a withdrawal.

## Check an ordered group of policy questions

Use `decideQueue`, `offerQueue` or `verifyQueue` from `interval-policy.mjs` with a live authority callback. Each invocation checks one history, reads each policy file once and rechecks the complete approval before returning any decisions. The [queue guide](../../docs/policy-queue.md) shows Python and JavaScript reading the same stamp. The host is responsible for identity, epoch changes and enforcing permission when acting on the result.

## Verify a decision from a Rego service

Use `decideContract`, `offerContract` or `verifyContract` from `interval-policy.mjs`. The [two-engine walkthrough](../../docs/review-contract.md) uses Node's Wire reader to verify a Python service running OPA. One host-approved contract names both policy files by digest. Each endpoint reads only its local file. A host can also supply a synchronous Rego evaluator as the last argument.

## Verify a release from a generated decision table

Use `prepareTable`, `decideTable`, `offerTable` and `verifyTable` from `interval-policy.mjs`. The [walkthrough](../../docs/decision-table.md) checks a receipt from a Python service using Rego. Keep only the prepared policy in memory. Each call still needs current host approval and evidence.

## Reopen only affected notes

Use `checkRollout` and `verifyRollout` from [rollout.mjs](rollout.mjs) to compare a saved review with an updated policy. Both readers need an independently approved history, the earlier table receipt, the current authorization for both revisions and the host's saved questions. [Run a two-language verification](../../docs/rollout.md) with four synthetic notes.
