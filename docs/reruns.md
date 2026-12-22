# Did a rerun change the recommendation?

For two reviewers of the **same** attempt, [compare their ordered capture files](build-review.md) and check which differences in their evidence histories are certain.

A release assistant sees a successful workflow. The contract tests and smoke tests finally passed. But this attempt has no Package result. Can the assistant reuse yesterday’s successful package check?

Here the team requires fresh passes for **all four named jobs in the same attempt**. The answer is unknown. The earlier receipt is stale. The team needs a new Package result before the checks can support a recommendation.

## Try it offline

From the checkout with PremiseWire installed, compare the two synthetic captures. Open `change.html` in a browser. Send the JSON to another program for verification.

```sh
cp examples/rerun/before.json trusted-before.json
cp examples/rerun/after.json trusted-after.json
premisewire compare-github trusted-before.json trusted-after.json > change.json
premisewire compare-github trusted-before.json trusted-after.json --format html > change.html
```

![Offline comparison showing a missing package check after two failures cleared](rerun.png)

Four jobs need another look. Only three changes explain the new verdict. If either failure remained, the verdict would still be refuted. If both cleared and Package retained its earlier pass, every required check would be supported. The new Unit tests job has a different ID but the same state, so it contributes no change to the verdict.

## Capture an existing GitHub.com run

GitHub permits [rerunning a subset of jobs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs). Select the repository, workflow, run, commit and required jobs independently. Use the [GitHub CLI attempt option](https://cli.github.com/manual/gh_run_view) to export each existing attempt separately. Check that the export identifies the expected workflow and contains the [jobs for that attempt](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt). Only the export step needs network access.

In a private working folder, set `repo` to the owner and repository, `run` to the numeric run ID and `sha` to the full lowercase commit you expect. This example assumes attempts 1 and 2 exist. Substitute your job names.

```sh
set -eu
for n in 1 2
do
  gh run view "$run" --repo "$repo" --attempt "$n" \
    --json url,workflowDatabaseId,databaseId,attempt,headSha,status,conclusion,jobs \
    > "raw-$n.json"
  premisewire capture-github "raw-$n.json" --sha "$sha" \
    --require 'Build' --require 'Tests' > "capture-$n.json"
done
premisewire compare-github capture-1.json capture-2.json > change.json
```

For progress within one attempt, save two exports under different filenames in observation order. Keep raw exports private. A capture omits logs, steps and unselected job rows. It still discloses the repository, commit, workflow ID, run ID, attempt, overall result, selected job names, job IDs and results.

The importer accepts a GitHub.com run URL ending in `/actions/runs/<id>/attempts/<n>` and checks any supplied selected job URLs against that run. Each job needs a unique positive numeric ID. IDs and attempts must fit within the exact integer range shared by Python and JavaScript, up to 9,007,199,254,740,991. Supply 1–16 distinct, printable job names of at most 160 characters each. Matching is exact and case-sensitive. Duplicate matches are ambiguous. The input limit is 8 MiB per file.

## Read the result

| Field | Interpretation |
| --- | --- |
| `after.status` | A completed failure or timeout refutes the checks. Every named job must complete successfully for support. Otherwise the result is unknown. |
| `after.run_conclusion` | The overall workflow conclusion is shown for context. It has no vote in the required checks. |
| `blockers` and `unresolved` | Required failures and timeouts appear separately from missing, pending, skipped, cancelled, neutral or other inconclusive results. |
| `revisit` | A selected job appeared, disappeared, changed ID, progressed or changed conclusion. |
| `receipt_current` | The earlier policy and active evidence for `checks.pass` still match. A new attempt always invalidates the earlier receipt. Within one attempt a queued job can start running while its state remains unknown and the receipt stays current. |
| `verdict_changed` | The two required-check verdicts differ. A fresh pass replacing another pass can change the evidence alone. |
| `explanation.changed` | These jobs changed between supported, refuted and unknown. |
| `explanation.sets` | Each group is a smallest set of later states that would give the later verdict if applied to the earlier states. These substitutions are hypothetical. No evidence from different attempts is combined into a receipt. |

The comparison requires equal repository, workflow ID, run ID, commit and required names. Identical captures are a `replay`. A later attempt is a `rerun`. Reversed attempts and selected job IDs reused between attempts are errors. A changed capture within one attempt is an `update`. The comparator rejects disappearing or replaced jobs, changes after completion and backward moves from running to queued. The caller establishes chronology. Waiting, pending, requested and queued share one phase, so ordering within it cannot be inferred.

To check an earlier recommendation saved through [the single-run importer](pilot.md), pass `--receipt earlier-receipt.json` to `compare-github`. A mismatch with the **earlier** capture is an error. The receipt covers its policy and active facts. It does not independently establish the repository or workflow. Keep the complete trusted captures.

A valid comparison exits 0 by default. Add `--fail-on-stale` to print the same result and exit 1 if the earlier receipt is stale. Invalid input or a failed verification exits 2. A successful command can still report unknown or refuted checks.

## Verify a handoff

Obtain both capture fingerprints from your own trusted observations or an authenticated source, independently of the received report. In the offline demo, use the two files copied from the checkout.

```sh
capture_pin() {
  python3 -c 'import json, sys; print(json.load(sys.stdin)["fingerprint"])' < "$1"
}
premisewire verify-github change.json \
  --before "$(capture_pin trusted-before.json)" \
  --after "$(capture_pin trusted-after.json)"
```

The capture fingerprint is SHA-256 over [canonical JSON](protocol.md) of the capture without its `fingerprint` field. Python rebuilds both evidence documents and receipts from the selected observations, repeats the comparison and checks every report field. The [Node.js verifier](../integrations/node/README.md#verify-a-github-checks-comparison) independently recomputes the job decisions and explanations from trusted captures and compares their pinned receipts. Give Node the original compact JSON with at most one trailing newline. HTML is a human-readable view only.

Python callers can use `capture_run(export, sha, required)`, `compare_runs(before, after, earlier_receipt=saved)` and `verify_change(report, before=earlier_pin, after=later_pin)` from `premisewire.github`. Omit `earlier_receipt` if no saved recommendation is available. Verification establishes consistency with the two pins. It cannot authenticate a writer, detect an unseen later attempt, evaluate branch protection or grant release authority.

## Explain a change in any PremiseWire policy

```sh
premisewire transition earlier.pw later.pw release.ready
```

The language operation `premisewire.explain_transition((policy, old_events), (policy, new_events), goal)` validates each log separately and compares the two four-state decisions. It returns both snapshot digests, verdicts, changed input states and the smallest sufficient groups. A replacement with the same active signs leaves the input state unchanged. Use receipts to inspect the evidence itself. The operation assumes the caller selected the right histories and their order. It does not require one log to extend the other.

The session name, sources, permissions and rules must match. A Python adapter may pass `allow_renamed_session=True` only after independently aligning the subject and input meanings. For GitHub use `compare-github`, which checks those bindings before comparing numbered job inputs.

With up to 16 relevant changes, the engine tests every combination in parallel using integer bit masks. It counts every minimum group in `total` and shows up to eight, selected by atom order. If the verdict stays the same, there is nothing to explain and `total` is zero. Beyond 16 relevant changes with a changed verdict, it returns the full relevant change set with `minimum=false`, `truncated=true` and `total=null`. The GitHub adapter stays within the exact limit.

[See the comparison with a workflow-only reader and a job-by-job reader](rerun-results.md).
