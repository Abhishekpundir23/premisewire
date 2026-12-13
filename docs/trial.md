# Compare two ways of reviewing a release

A release engineer looks up the required jobs. Another engineer sees those jobs and a suggestion about the current verdict and the earlier receipt. Do their answers differ? Which agrees with an independent review? How long did they spend, including corrections?

The operator issues two offline sessions from the same [frozen pilot](pilot-replay.md). Each reviewer sees every eligible case once in the initial pass, with a single method for the entire run. The other reviewer gets the opposite method. A separate reviewer supplies the reference. The operator can compare the recorded answers without running a service.

## Try a worked example

From the checkout, create an offline report using deliberately incomplete, scripted answers.

```sh
PYTHONPATH=src python3 -m experiments.trial --demo > paired.html
```

Open `paired.html`. Select **Reviewers disagree**, then **Incomplete reference**. Both methods have 13 scored answers, yet only 12 concern the same fully labelled cases. The first row of the error table uses these 12 pairs. [See how the example was constructed](trial-results.md).

## Prepare two independent sessions

The [installed CLI](../README.md#run-it-in-a-minute) works without a network. This walkthrough uses the fictional repository and temporary files. For a real review, freeze an authorized sample and agree on handling, retention and what counts as a correct answer first. Choose neutral case IDs and two distinct reviewer aliases before assignment. Keep the alias-to-person mapping private.

```sh
work=$(mktemp -d)
cd "$work"
premisewire pilot demo | premisewire pilot freeze - > frozen.json
pilot=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])' < frozen.json)
premisewire trial design frozen.json --expect "$pilot" \
  --reviewer left --reviewer right > design.json
design=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])' < design.json)
echo "$work"
echo "$pilot"
echo "$design"
for who in left right; do
  premisewire trial task frozen.json design.json --expect "$design" \
    --reviewer "$who" --format html > "$who.html"
done
premisewire pilot sheet frozen.json --expect "$pilot" --format html > reference.html
```

Retain the original pilot and design digests independently at creation. Later commands use the design digest to check both the allocation and its underlying pilot. Reading a new digest from a file received later would defeat that check.

Give each participant **only their own HTML file**. Keep both JSON files with the operator. The independent reference reviewer receives only `reference.html`. That person should decide both fields from the observations, leave timings empty and return the downloaded form before seeing either participant's answers. The reference is a separate judgment and may itself be wrong.

The default scope is `development`. When rules are settled, issue a separate design and reference worksheet with `--scope holdout` on both commands. Use `--scope all` only for a combined analysis. The holdout uses its own digest when issued separately. Do not give a reviewer additional copies of the same cases to simulate new observations.

### Reviewer instructions

1. Open the assigned HTML offline. Check the reviewer alias. Read the rules before selecting **Start case**. The raw observations appear on both methods. Assisted cases add a suggestion. Both answers start blank.
2. Assess the **later verdict**. All required jobs must have succeeded for Supported. A failure or timeout means Refuted. Otherwise choose Unknown, even if the workflow itself passed.
3. Assess the **earlier citation**. Choose Current only when the attempt and all completed successes, failures and timeouts match by name, job ID and outcome. A new attempt makes an old receipt stale even if the verdict is unchanged.
4. Select **Save answer** or **Skip**. Skips leave both answers blank. Revisit earlier cases for corrections. Saving again adds an attempt. A skip cannot erase a saved answer. Each case permits up to ten attempts.
5. Select **Download JSON** regularly and before closing the page. There is no autosave. A download includes only saved and skipped attempts. An open attempt and the time spent on it cannot be recovered. Flag interruptions to the operator.

The page times each attempt from Start until Save or Skip using the browser's monotonic clock. Hiding the tab, a missing clock or an out-of-range duration leaves a missing time. Timing does not measure continuous attention, work before starting or time spent outside recorded attempts. Record interruptions separately and leave the timing comparison disabled if the observations are unreliable.

### Reissue an interrupted session

The commands below create empty response files for the walkthrough. For an actual review use the original downloaded JSON files instead and keep each download under a distinct name. Avoid overwriting a participant's responses. The last command demonstrates reissuing the left task.

```sh
for who in left right; do
  premisewire trial task frozen.json design.json --expect "$design" \
    --reviewer "$who" --format responses > "$who.json"
done
premisewire pilot sheet frozen.json --expect "$pilot" --format reviews > reference.json
premisewire trial task frozen.json design.json --expect "$design" \
  --reviewer left --resume left.json --format html > left-resumed.html
```

The operator can pass the latest partial file to `--resume` and return the regenerated page to the same reviewer. It reopens at the first untouched case and retains the saved attempts. Resume requires the original task, reviewer and order. Earlier cases must have at least a skip before later cases can have attempts. Submit one final file per reviewer. Do not concatenate downloads. Keep old files if the history needs an independent audit.

## Compare and verify

Use the operator's saved files. With the blank forms above the report should have 12 eligible cases and zero scored pairs. Omit a missing reviewer or reference entirely. Unknown is a real answer, whereas a blank answer is missing.

```sh
premisewire trial report frozen.json design.json --expect "$design" \
  --responses left.json --responses right.json --reference reference.json > report.json
premisewire trial report frozen.json design.json --expect "$design" \
  --responses left.json --responses right.json --reference reference.json \
  --format html > report.html
premisewire trial verify frozen.json design.json report.json --expect "$design" \
  --responses left.json --responses right.json --reference reference.json
```

Use `--observed` on both report and verification commands only to attest to actual reviewer sessions with usable timing records. The option is off by default and cannot authenticate anyone. Scripted fixtures and browser automation do not qualify. No score or duration grants permission to release.

When both final answers exist and differ, [request evidence for just the disputed fields](challenge.md#start-from-two-actual-review-files). The challenge keeps the original answers intact and excludes reviewer names, timing and edits from the messages.

### Read the denominators

- An answer consists of a verdict and a receipt judgment. The most recent recorded answer counts. A revision changes either field from the previous answer. Repeated identical saves cost time but do not count as corrections.
- A **conflict** is a disagreement between the two final answers. It can exist without a reference. A **scored pair** requires both answers and both reference fields. A wrong answer counts once even if both fields differ. The method-specific rows also include answers whose peer did not finish. False positives use scored Supported answers as the denominator.
- A **timing pair** needs both final answers and valid times for every attempt on each side, including previous skips. Scoring and timing can cover different cases. Compare their coverage before interpreting either. A missing clock invalidates that side's total.
- For attested sessions, JSON reports medians in microseconds over the same timed cases. With equal timed manual counts per reviewer and at least one pair, `reduction_bps` is `floor(10000 × (manual − assisted) / manual)`. The page shows the corresponding signed change from manual, so a shorter assisted time is negative there. If counts differ, the percentage is withheld. Even balanced counts cannot remove learning effects, case difficulty, self-selection or a mistaken reference.

## Allocation and interoperability

`premisewire/trial-design/1` binds the normalized pilot, sorted aliases, scope and allocation. For each split, rank eligible runs by SHA-256 over canonical JSON `["premisewire/trial-order/1",repository,workflow_id,run_id]`, breaking ties by run ID. Choose half the runs rounded up to minimize the absolute case-count gap, preferring lexicographically earlier index sets on ties. Interleave this group with its complement. The first alias starts manual in development and assisted in holdout. Cases within a run use case ID order. Each split keeps its assignment when combined. This is deterministic counterbalancing. Aliases do not randomize participant selection.

`trial task` defaults to `premisewire/trial-task/1` JSON. It includes only the assigned observations and suggestions. A manual case has `suggestion: null`. The suggestion in an assisted case includes the verdict, receipt status and lists of affected, unresolved and blocking jobs. HTML embeds all cases assigned to that participant. The Start button controls presentation only.

`premisewire/trial-responses/1` binds the design, task digest and reviewer alias. Keep every case ID in task order. Each `history` is a list of zero to ten records with exactly `status`, `receipt_current` and `elapsed_ms`. Both answers are null for a skip. Otherwise use `supported`, `refuted` or `unknown` and a JSON boolean. Time is an integer from 1 through 86,400,000 milliseconds or null. A script may leave empty histories anywhere for scoring. The browser resume rule is stricter.

`premisewire/trial-report/1` binds the complete response files and normalized reference fields by digest, including prior attempts that did not affect the final score. Verification recomputes the full JSON report. A valid report can contain errors and disagreements. Bad files or a mismatch produce exit code 2. Every command shares an 8 MiB input budget and permits at most one stdin stream. Hashes establish consistency with retained inputs. They cannot prove identity, attention, independence or complete event collection.

The same operations are available from `premisewire.trial` through `design_trial`, `trial_task`, `response_template`, `resume_responses`, `trial_report` and `verify_trial_report`. Use `expected=` with the pilot digest when creating the design and its design digest for issuing tasks, scoring and verification.
