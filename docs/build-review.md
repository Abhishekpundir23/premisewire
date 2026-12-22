# Did both reviewers see the same build?

Two release reviewers tracked the same GitHub Actions attempt. One saved the Unit result before the Build result. The other kept only the opening and closing snapshots. Both ended with passing tests. Did the second reviewer also see Unit pass first?

Run `review-build` on [saved captures](reruns.md) to check the decision history and the evidence history separately. The commands read local files. They need no GitHub access, database or running service.

## Try a two-job release

From a checkout with PremiseWire installed, run these blocks in the same shell. The example creates synthetic files for a trusted collector and a second reviewer. A real reviewer uses its own local copies and obtains the expected context independently.

```sh
d=$(mktemp -d "${TMPDIR:-/tmp}/build-review.XXXXXXXX")
python3 -m examples.build_review_demo "$d/collector"
python3 -m examples.build_review_demo "$d/reviewer"
```

**At the trusted collector**, pin both histories in collection order. Here the left desk recorded each update as a single local save. The right desk has snapshots alone.

```sh
a="$d/collector"
premisewire pin-build \
  --left "$a/start.json" "$a/unit.json" "$a/final.json" --left-commits \
  --right "$a/start.json" "$a/final.json" > "$d/context.json"
```

Inspect the repository, workflow ID, run ID, attempt, commit SHA, selected jobs and both modes in the context. Protect this file separately. Regenerating it from a sender's untrusted files would let the sender choose what the reviewer accepts.

**At the sending desk**, produce the report.

```sh
premisewire review-build \
  --left "$a/start.json" "$a/unit.json" "$a/final.json" \
  --right "$a/start.json" "$a/final.json" \
  --expect "$d/context.json" > "$d/report.json"
```

**At the receiving desk**, recompute the report and print its explanation only if the bytes match.

```sh
b="$d/reviewer"
premisewire review-build \
  --left "$b/start.json" "$b/unit.json" "$b/final.json" \
  --right "$b/start.json" "$b/final.json" \
  --expect "$d/context.json" --verify "$d/report.json" --text
```

Expect **the same verdict history** and **uncertain evidence history**. Both desks went from unknown to supported. The right desk might have received Unit first, Build first or both together. Only one of those three sequences matches the left. Use [explain-build](build-explanation.md) to identify the capture interval to check and the effect of each possible answer.

## Verify the packet in Node.js

The [Node.js implementation](../integrations/node/build-review.mjs) accepts parsed local captures and the original packet bytes. This example reads only the trusted fixture files as JSON. It passes the sender's report unchanged.

```sh
node --input-type=module - "$d" <<'JS'
import {readFileSync} from 'node:fs';
import {verifyBuildReview} from './integrations/node/build-review.mjs';
const read = name => readFileSync(process.argv[2] + '/' + name);
const sample = name => JSON.parse(read('reviewer/' + name + '.json'));
const left = ['start', 'unit', 'final'].map(sample);
const right = ['start', 'final'].map(sample);
const report = verifyBuildReview(read('report.json'), left, right, JSON.parse(read('context.json')));
console.log(report.exact.verdict, report.exact.evidence, report.exact.shared);
JS
```

Expect `same uncertain 1`.

## What the report checks

* **Scope.** Use 2–256 `capture-github` files per desk from one attempt with the same required jobs and job IDs throughout. The opening must include all required jobs before any of them has succeeded, failed or timed out. A later observation cannot establish how earlier evidence arrived. For separate attempts, use [compare-github](reruns.md).
* **Order.** The context pins every capture fingerprint, including repeated polls and phase changes. The collector must supply the true order. Neither equal phases nor file timestamps establish chronology. The reader rejects missing jobs, regressions, changed completed results and mismatches with the authorized histories. The desks may close at different stages of the run.
* **Grouping.** By default a snapshot records an endpoint. Use `--left-commits` or `--right-commits` only when that desk has recorded that each new group became visible together. Polling alone cannot establish an atomic save. The modes are fixed in the context.
* **Positions.** `left.publications` and `right.publications` identify the one-based capture positions that added decisive evidence. `blockers`, `unresolved` and `changed` use one-based job positions in the context's sorted `required` list. A job can change phase without changing its evidence.
* **Decisions.** Read `exact.verdict` and `exact.evidence` for this attempt. The verdict covers the selected checks. The workflow can still fail on another job. Check each desk's run status and conclusion separately. Each job can add a decisive result only once. A failure or timeout stays blocking, and a pass requires every selected job to succeed. This allows an exact verdict comparison even when the order of the evidence is uncertain. The counts `exact.left`, `exact.right` and `exact.shared` describe possible evidence histories and their overlap. They are not probabilities.
* **Audit.** `analysis` retains the [bounded gap analysis](journal-gaps.md) and its original observations. It can withhold a result above 256 schedules per desk. The separate `exact` calculation exploits the single-attempt rules and can still resolve the question.

## File and exit behavior

Use `-` for at most one input. Each desk's capture files together must fit in 8 MiB, as must its canonical JSON list. The context and report are limited to 1 MiB each. The JSON output is canonical UTF-8 without a trailing newline. Preserve it byte for byte. Add `--text` to either form of `review-build` for a human-readable explanation.

An invalid history, wrong context or failed verification exits 2 with no report. Exit 0 means the comparison or verification succeeded. The selected checks may still be unresolved or blocked. The report cannot authorize a release.
