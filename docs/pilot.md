# First pilot — release evidence for agent teams

**Customer hypothesis.** An engineering lead already runs CI, a review assistant and a QA workflow. After a rerun, the assistant sometimes relies on an earlier success. The team spends time reconstructing who knew what before a recommendation. A useful pilot would flag those stale decisions in a read-only report.

Start with teams that can show a specific incident and its historical job records. Ask for one release that had a late correction, the timeline, how much time went into reconciliation, and who would pay to prevent a repeat. If the current CI dashboard already answers the question cheaply, move on.

The [offline review kit](pilot-replay.md) is ready to try with synthetic data or authorized captures. See the [comparison and limitations](pilot-results.md) before proposing a trial.

## Produce the first case

The importer consumes a trusted [GitHub CLI run export](https://cli.github.com/manual/gh_run_view) offline. The operator chooses the repository, workflow, run and expected commit. The program never changes a workflow, check, release, review or branch. The following uses this repository's verification workflow. Run it from a checkout at the revision being evaluated after selecting its run.

```sh
sha=$(git rev-parse HEAD)
run=$(gh run list --workflow test.yml --commit "$sha" --limit 1 --json databaseId --jq '.[0].databaseId')
attempt=$(gh run view "$run" --json attempt --jq .attempt)
gh run view "$run" --attempt "$attempt" --json headSha,databaseId,attempt,jobs > jobs.json
premisewire from-github jobs.json --sha "$sha" \
  --require 'Python 3.11' --require 'Python 3.12' \
  --require 'Python 3.13' --require 'Python 3.14' > checks.pw
premisewire ask checks.pw checks.pass
premisewire receipt checks.pw checks.pass > checks-receipt.json
```

Inspect the generated source in Studio by pasting it under **Source**, setting **Goal** to `checks.pass` and selecting **Run**. Use the read-only MCP process to expose the same snapshot to an agent. The operator should verify the expected workflow identity and the freshness of the attempt before using the report.

Required job names match exactly, with 1–16 distinct names. A successful completed job supplies positive evidence. Failure and timeout supply negative evidence. A missing, skipped, cancelled, neutral, pending or unrecognized result remains unknown. Duplicate names and mismatched commits are errors. Each run attempt and required job list has a separate policy. Create a new snapshot after a rerun. The generated result describes only those named jobs. It does not evaluate branch protection, reviewer eligibility, or authorization to ship.

## Follow a recommendation across attempts

For a rerun, use [attempt-specific captures](reruns.md) of the same workflow and commit. Compare the two against the original receipt. Have a second reader verify the report using independently stored fingerprints. Record which jobs need review, whether the answer changed and how long the reviewer needed to reconcile it. Keep the team's preferred job-by-job comparison as a control. It matched every verdict in the [synthetic experiment](rerun-results.md).

## Check who relied on the earlier answer

For two observations of a single attempt, use [a network of decision records](network.md#connect-a-checks-document) to follow the checks into QA, packaging and a downstream recommendation. Compare the review list with the customer's own dependency map. Measure how many reviews confirmed a different answer, how many required fresh evidence for the same answer, and how many were blocked. If the team cares only about changed verdicts, record that separately. Cross-attempt comparisons stay in the rerun tool because a new attempt starts a different history.

## Compare a proposed response with the evidence

For each previously supported recommendation, record the step a reviewer or assistant proposed before seeing the replay. Use [the read-only checker](followup.md) to compare it with the prescribed step. Capture disagreements and time spent resolving them. If the proposal was based on an older record, record that separately even when the proposed step matches. Do not replace the reviewer's independent judgment with the checker as the reference answer. The [receiver experiment](../experiments/receiver/RESULTS.md) used structured synthetic evidence and a fixed policy. A team may prefer a different rule.

## Replay a delay within a workflow attempt

Save [three trusted captures](reruns.md#capture-an-existing-githubcom-run) of one GitHub Actions attempt. Use `capture-github` with the same pinned commit and required jobs for each, retaining the first records, a partial result and the last update in order. Check the repository, workflow, run and attempt independently. The [offline example](../examples/ci_replies.py) consumes only the resulting selected-job captures.

```sh
PYTHONPATH=src python3 examples/ci_replies.py start.json review.json latest.json
```

The example connects those jobs to the five simulated readers from the [network example](network.md). It assumes QA has a separate passing device check. It delivers the later reply first, then verifies the earlier reply against the same latest snapshot. Check `reviewed_to_latest.new_evidence` to see which jobs supplied new evidence while the earlier response was delayed. A job moving from queued to running can change the capture without supplying a decisive observation.

The example rejects regressions, incompatible captures and separate attempts. For separate attempts use `compare-github`. Python applications can use `premisewire.github.from_capture(record)` to validate a saved capture and recover the corresponding checks document. Protect captures as private data and replace the simulated readers with the team's actual policies before evaluating a pilot.

## Separate an obsolete claim from a wrong answer

If the team has a trusted archive record, compare a saved proposal with a [decision brief](brief.md) at the reviewer's chosen publication. Record changes in the decision, the citation and the revision separately. A desk may need a new citation even when the verdict holds. Ask the reviewer whether that distinction matters to their workflow. Compare the cost with displaying a direct application check. Keep observations about free-text explanations separate from agreement on the structured fields.

## Compare review methods

Use the [paired trial](trial.md) for a side-by-side comparison. Two reviewers take opposite roles on each run. Collect reference labels separately before revealing their answers. Keep paired error counts distinct from per-method coverage. Do not use scripted durations to evaluate a commercial target. A difference in reviewer speed can distort the comparison even when all tasks are complete.

## Offer to test with a buyer

Proposed fixed-price discovery pilot for **US$500** over two weeks, subject to buyer feedback. The price is an untested hypothesis. No customer commitments are implied.

- One repository, one workflow, up to 30 historical decisions. No production writes or automatic releases.
- During onboarding, the customer identifies required jobs and defines what counts as a stale recommendation. Both parties agree on data handling and retention before any export.
- Compare their existing evidence review with a replay report using the same cases. Hold back a third of eligible runs, rounded up, until the rules are frozen. Keep every comparison from a run together. Have the customer label outcomes independently.
- Deliver corrections traced to source IDs, unresolved conflicts, exclusions and a timing comparison. Include a reproducible case for every disagreement.
- Proposed go/no-go criteria are zero incorrect positive verdicts in the sample, at least 30% less median review time, and a buyer willing to fund continuation. Report sample sizes and every exception. Passing would justify a larger trial only.

For an operated service, the next engineering work is authenticated producers, tenant separation, durable delivery and retry, privacy controls, observability, and a tested backup and recovery process. Avoid building billing and hosted infrastructure until buyers demonstrate a recurring problem.

## Where the idea fits

[Agent2Agent](https://a2a-protocol.org/latest/specification/) defines the exchange of messages, tasks and artifacts. A PremiseWire packet can travel as data in a messaging system. No A2A certification or adapter is claimed. [W3C PROV](https://www.w3.org/TR/prov-dm/) describes provenance and invalidation. [Assumption-based truth maintenance](https://www.sciencedirect.com/science/article/pii/0004370286900809) has a long research history.

Our product hypothesis is that teams will pay for a small portable record that can invalidate a stale recommendation, identify disputed inputs, and reproduce the outcome on a second machine. The commercial test is whether that saves work beyond a CI dashboard, an event log and a few rules the customer already maintains.
