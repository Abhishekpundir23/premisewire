# Review saved GitHub Actions decisions offline

A build passes again after a rerun. Can the release assistant keep citing the first build? This review checks two things for every pair of observations. Do all required jobs now pass? Does the earlier receipt still describe the evidence?

The operator chooses the workflow and required jobs. A reviewer sees the raw job observations, records answers and returns a JSON file. The operator compares those answers with PremiseWire and a conventional job-by-job checker. All steps run locally with the [installed CLI](../README.md#run-it-in-a-minute). Nothing calls GitHub or grants release authority. Treat all generated files as private, including the HTML and downloads.

## Try the synthetic sample

Run from a checkout. The examples use a new working directory in the system temporary folder. For private material, use a protected location with the agreed retention policy instead.

```sh
work=$(mktemp -d)
premisewire pilot demo > "$work/plan.json"
premisewire pilot freeze "$work/plan.json" > "$work/frozen.json"
pin=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])' < "$work/frozen.json")
echo "$work"
echo "$pin"
premisewire pilot sheet "$work/frozen.json" --expect "$pin" --format html > "$work/worksheet.html"
premisewire pilot sheet "$work/frozen.json" --expect "$pin" --format reviews > "$work/answers.json"
```

Save this first digest separately. The demo should give `8517d3d7e36d664733f8b9c833fd803886495f870e0c726edfd108061c3a9fc1`. When receiving a file later, use your original digest. Anyone able to replace both the file and your digest can create a different sample.

**Give the reviewer only the worksheet.** Open `worksheet.html` in a browser. Each case shows the two attempts, required job names, IDs, statuses and conclusions. The worksheet omits all calculated answers and the workflow conclusion. For automation, omit `--format html` to receive these observations as JSON.

1. Choose **Supported** if every required job completed successfully in the later observation. Any required failure or timeout gives **Refuted**. Choose **Unknown** otherwise, including a partial rerun missing a required job.
2. Choose **Current** only if the attempt and the entire set of decisive results match. Compare each success, failure and timeout by job name, ID and conclusion. Queued to running alone leaves the receipt current. A new attempt always expires the citation.
3. Leave unobserved answers and timings blank. Use **Download JSON** before closing the tab. There is no autosave. The file contains the pilot digest, case IDs and the answers. Keep it separate from the computed results.

For this walkthrough `answers.json` is a blank form. For a reviewed run, replace it with the download before generating and verifying reports. Preserve an independent copy. The saved form does not authenticate a reviewer.

```sh
premisewire pilot report "$work/frozen.json" --expect "$pin" \
  --reviews "$work/answers.json" > "$work/report.json"
premisewire pilot report "$work/frozen.json" --expect "$pin" \
  --reviews "$work/answers.json" --format html > "$work/report.html"
premisewire pilot verify "$work/frozen.json" "$work/report.json" \
  --expect "$pin" --reviews "$work/answers.json"
premisewire pilot replay "$work/frozen.json" run-01-2 --expect "$pin" \
  --format html > "$work/case.html"
```

Open `report.html` to inspect 12 development cases and the two exclusions. In `case.html`, Tests recovered on a partial rerun, but Build has no fresh result. The named jobs remain **unknown** even though the workflow succeeded. Remove `--format html` from `replay` to produce a [standard comparison](reruns.md) that a second reader can check from separately retained capture fingerprints.

`verify` rebuilds the exact JSON report for the selected scope and supplied answers. A faithful report containing a disagreement is valid. Check `rows[].differences` and the denominators before acting. Bad input, a different digest or an altered report returns exit code 2. HTML is a presentation of the data. Regenerate it locally from the verified inputs.

## Use your own captures

Use [capture-github](reruns.md) to save each observation first. Choose the expected repository, workflow ID, run ID, full commit SHA and required jobs from trusted records independent of the files under review. The command below uses the included single-run example.

```sh
premisewire pilot plan --repository example/parcel --workflow-id 42 \
  --require 'Contract tests' --require Package --require 'Smoke tests' --require 'Unit tests' \
  --pair parcel-1 815 f2c956c87e87d491eb1c5437f17bb8ce04191252 \
  examples/rerun/before.json examples/rerun/after.json > "$work/parcel.json"
premisewire pilot freeze "$work/parcel.json" > "$work/parcel-frozen.json"
```

Repeat `--pair ID RUN_ID SHA BEFORE AFTER` in one command for 1–30 comparisons in the same workflow. Use neutral IDs beginning with a lowercase letter, followed by up to 47 lowercase letters, digits, hyphens or underscores. Required jobs match 1–16 distinct names exactly. A CLI operation accepts at most 8 MiB of input across its files and one `-` for stdin.

Choose the sampling window and the rules for forming pairs before inspecting results. Save a rationale for omissions. The digest protects the included sample after selection. It cannot prove completeness, capture freshness, collection time or who supplied a capture.

### What the freeze binds

- `premisewire/pilot-plan/1` embeds each pair of captures. Freeze sorts job names and case IDs and recomputes each capture. Invalid structure, duplicate case IDs or malformed pins stop the command. A bad capture, wrong identity, mismatched job set, inconsistent progression or unchanged observation is listed as an exclusion. Only the first valid occurrence of a pair in case ID order counts, even if its reverse is also admissible.
- Conflicting histories for one run and ambiguous job ID ownership exclude affected groups. Different observations from the same run, including later attempts, always stay together. Multiple comparisons from a single run are correlated.
- With at least three eligible runs, hold out the first third of runs rounded up after sorting by SHA-256 of canonical JSON `["premisewire/pilot-split/1",repository,workflow_id,run_id]`, then by run ID. Otherwise there is no holdout. Excluded cases inherit their run's assignment. Excluded-only groups stay in development.
- `premisewire/pilot/1` contains the normalized plan, assignments and reasons. Its digest is SHA-256 over the canonical object without the digest field. Every command accepting a frozen pilot recomputes it and checks `--expect`.

### Keep the holdout separate

The default scope is `development`. Freeze the interpretation rules before opening the holdout. Keep the complete file with the operator. The split relies on procedure because the file contains all answers and `replay` can read any eligible ID. Give a separate worksheet to the holdout reviewer.

```sh
premisewire pilot sheet "$work/frozen.json" --expect "$pin" --scope holdout \
  --format html > "$work/holdout.html"
premisewire pilot sheet "$work/frozen.json" --expect "$pin" --scope holdout \
  --format reviews > "$work/holdout.json"
premisewire pilot report "$work/frozen.json" --expect "$pin" --scope all \
  --reviews "$work/answers.json" --reviews "$work/holdout.json" > "$work/all.json"
premisewire pilot verify "$work/frozen.json" "$work/all.json" --expect "$pin" --scope all \
  --reviews "$work/answers.json" --reviews "$work/holdout.json"
```

For held-out performance, use `--scope holdout` and its form alone. The combined view measures the full sample. Each `premisewire/pilot-reviews/1` form carries the original pilot digest and a list of rows. Supply disjoint forms. Unknown, duplicate, excluded and out-of-scope IDs fail. Missing rows and null answers stay unmeasured.

| Field | Meaning |
| --- | --- |
| `id` | Eligible case in the chosen scope |
| `status` | `supported`, `refuted`, `unknown` or null. Unknown is a judgment |
| `receipt_current` | true, false or null |
| `baseline_ms`, `premisewire_ms` | Independently measured integer milliseconds from 1 to 86,400,000 or null |

For separate reviewer sessions with timed attempts and corrections, use the [paired trial](trial.md) on the same frozen sample. Its scoring keeps reference labels independent of both participants.

## Interpret the report

A false positive is a supported prediction with a different supplied verdict. Its denominator is labelled supported predictions. Verdict and receipt agreement use separate denominators. The conventional checker reads the same validated captures and computes both answers directly from jobs. Agreement can reveal consistency between implementations, but both could share an incorrect policy.

Only rows with both durations enter either median. The JSON stores medians in microseconds to preserve half milliseconds. Reduction in basis points is `floor(10000 × (baseline − assisted) / baseline)`. Negative values indicate slower assisted reviews. With no pairs all three figures are null. The worksheet accepts manual observations. It cannot control for learning, method order or reviewer differences. Agree on the same task, start and end conditions and independent labeling before measuring.

In Python, `premisewire.pilot` exposes `freeze_pilot(plan)`, `pilot_sheet(frozen, expected=pin)`, `review_template(sheet)`, `pilot_report(frozen, expected=pin, reviews=forms)` and `verify_pilot_report(report, frozen, expected=pin, reviews=forms)`. Sheet, report and verification accept `scope=`. Use `replay_pilot_case(frozen, case_id, expected=pin)` to reproduce a case without the reviews.

See the [synthetic results](pilot-results.md) and the proposed [customer protocol](pilot.md).
