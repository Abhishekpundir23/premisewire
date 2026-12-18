# Send changed jobs and keep every build observation

A build passed when the release assistant paused. It passes again when the assistant resumes. A job may have failed and recovered in between. A **run patch** carries every observation the collector recorded after the assistant’s checkpoint, including outages. It leaves out job rows the receiver can reconstruct from its checked history.

The patch answers an evidence question. The host separately checks who may view the report. A review about a past result can be true even when a live release decision needs another look.

## Try a failure and recovery

From the checkout on Python 3.11–3.14, run the following commands and open `renewals.html`. Select **Try endpoints only** to see what a reader misses by comparing the first and last verdicts. Switch on **Include control messages** to count withdrawal and confirmation traffic.

```sh
PYTHONPATH=src python3 -m experiments.renewals
PYTHONPATH=src python3 -m examples.renewal_demo > renewals.html
```

The [11 scenarios](../experiments/renewals/RESULTS.md) include a lost acknowledgement, permissions withdrawn on either side and recovery from a bad cache. The [timing comparison](../experiments/renewals/COST.md) separates the cost of creating the response from checking and committing it. Use a [full feed](observer.md) to initialize a receiver. A [delta](feed-delta.md) remains useful when a receiver only supports full captures.

## Send, inspect and publish

This separate example uses the two captures in `examples/rerun`. A required job fails in the original attempt. The rerun omits one required job. The resulting verdict is `unknown`, even though the workflow itself completed successfully. Each digest below is fixed independently of the delivery. In a real system, obtain the case and authorized digest over a trusted channel and authenticate the receiver’s checkpoint.

```sh
set -eu
export PYTHONPATH=src
work="$(mktemp -d)"
a=ae5f8d2994af23356c19fb2df5fc08303752cdde1cf3dfd42f5199c9830f7775
b=3437df4ac91c8a2c97f3c6a481aeb97aeab036f48eae3af4222dcd2d2de48377
python3 -m premisewire observer build --case parcel examples/rerun/before.json > "$work/base"
python3 -m premisewire observer build --case parcel examples/rerun/before.json \
  examples/rerun/after.json > "$work/target"
python3 -m premisewire tracked init "$work/desk.db"
python3 -m premisewire observer apply "$work/desk.db" "$work/base" --case parcel --expected "$a"
python3 -m premisewire observer head "$work/desk.db" --case parcel > "$work/ack"
python3 -m premisewire observer patch "$work/target" --case parcel --since "$work/ack" > "$work/update"
python3 -m premisewire observer inspect-patch "$work/update" --base "$work/base" \
  --case parcel --expected "$b"
python3 -m premisewire observer restore-patch "$work/update" --base "$work/base" \
  --case parcel --expected "$b" > "$work/rebuilt"
cmp "$work/rebuilt" "$work/target"
python3 -m premisewire observer apply-patch "$work/desk.db" "$work/update" \
  --base "$work/base" --case parcel --expected "$b"
```

Here the patch is 383 bytes, the delta 1,374 and the full history 2,520, excluding the CLI newline. Only `apply` and `apply-patch` publish to SQLite. An `advanced` result commits the new head. A retry returns `duplicate`. A matching older history returns `delayed` and leaves the newer committed head in place. Never replace a newer cache with an older reconstruction. Recheck the live head and tickets when serving a report.

## Use Python or Node.js

The snippets use the files from the previous commands. Run each from the checkout in the same shell.

```sh
python3 - "$work" "$b" <<'PY'
from pathlib import Path
import sys
from premisewire import canonical
from premisewire.protocol import decode
from premisewire.run_patch import feed_patch, inspect_patch, restore_patch

root = Path(sys.argv[1])
packet = feed_patch((root / "target").read_bytes(), since=decode((root / "ack").read_bytes()))
assert canonical(packet) + "\n" == (root / "update").read_text()
opts = dict(base=(root / "base").read_bytes(), case_id="parcel", expected=sys.argv[2])
assert restore_patch(packet, **opts) == decode((root / "target").read_bytes())
event, = inspect_patch(packet, **opts)["events"]
assert (event["kind"], event["before"], event["after"]) == ("verdict", "refuted", "unknown")
PY
```

In Python, `RunObserver(path).apply_patch(packet, **opts)` verifies the update against the committed prefix in the publication transaction. The [Node.js integration](../integrations/node/run-patch.mjs) produces and verifies packets offline.

```sh
node --input-type=module - "$work" "$b" <<'JS'
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { encodeChallenge } from './integrations/node/challenge.mjs';
import { buildRunPatch, inspectRunPatch, restoreRunPatch } from './integrations/node/run-patch.mjs';

const [dir, expected] = process.argv.slice(2);
const read = name => readFileSync(join(dir, name));
const packet = buildRunPatch(read('target'), { since: JSON.parse(read('ack')) });
assert.equal(encodeChallenge(packet) + '\n', read('update').toString());
const opts = { caseId: 'parcel', base: read('base'), expected };
assert.deepEqual(restoreRunPatch(read('update'), opts), JSON.parse(read('target')));
const [event] = inspectRunPatch(packet, opts).events;
assert.deepEqual([event.kind, event.before, event.after], ['verdict', 'refuted', 'unknown']);
JS
```

## Read the changes

A `premisewire/run-impact/1` record gives the case, target digest, starting offset, final revision and ordered events. Each available event compares the new observation with the previous **available** capture. `receipt_current` compares those two job receipts. It says nothing about the original reviewer’s receipt or permission. Keep the result private to the trusted host. Job names and status changes may themselves be sensitive.

| Kind | What the host observed |
| --- | --- |
| `outage` | No capture at this revision. Wait if this is the latest observation. |
| `verdict` | The required job verdict changed. |
| `proof` | The verdict held but the job receipt changed. |
| `jobs` | Job records changed without changing the verdict or receipt. |
| `workflow` | Only the workflow status or conclusion changed. |
| `replay` | The same capture returned after an outage. The gap remains in the history. |

Available events also carry the revision, attempt, previous and current verdicts, changed job names, `after_outage` and `skipped_attempts`. The last counts missing attempt numbers. It cannot reveal what happened during them. Use the [review check](recheck.md) to decide which follow-ups a reviewer needs across the entire interval.

## Wire and recovery rules

- The canonical JSON object has exactly `format` (`premisewire/run-patch/1`), `case`, `offset`, `base`, `digest` and `steps`. The positive offset and base digest refer to the acknowledged prefix. The target digest covers the complete reconstructed [run feed](observer.md). A message may end in one LF.
- One step is either `null` for an outage or an object containing `attempt`, `status`, `conclusion` and `rows`. The status and conclusion describe the workflow. Each row is `[index, job ID, job status, job conclusion]`. Indexes start at zero in Unicode code point order of required job names. List changed rows in strictly increasing order. Unfinished conclusions are null.
- An outage preserves the last available jobs for reconstruction. A new attempt starts with every job missing. Include all jobs present in that attempt, even when their conclusions match the earlier attempt. An unchanged adjacent poll is invalid. An empty step list acknowledges the same history.
- Both readers rebuild the job policy, receipts and fingerprints and check the entire order, including job IDs across attempts. They reject repeated rows, lost revisions, conflicting cached history and a mismatched authorized digest. The [observer limits](observer.md#operational-limits) of 256 total samples and 8 MiB apply to the restored feed as well as the transfer.
- A missing or short cache or committed prefix requires a full transfer (`NeedFullFeed`, CLI exit 3). Invalid input or conflict gives exit 2. A corrupt external cache may be replaced with a separately authorized full feed after checking it against the committed prefix. A conflicting committed branch needs independent reconciliation.

For a replacement report, retire the [original offer](review-outbox.md) and preserve its historical receipt. Prepare fresh local tickets on both desks and use a new request ID for the [independent exchange](review-exchange.md). A patch never grants access. The host remains responsible for observing changes, routing notices, verifying identity and handling late responses.
