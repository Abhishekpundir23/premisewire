# When a workflow conclusion hides a changed recommendation

Suppose a release needs **Build** and **Tests** to pass in the current attempt. Both passed yesterday. Today the rerun includes Build but omits Tests. Even if the workflow still reports success, the new attempt contains no pass for Tests. Under this policy, the evidence for release is now incomplete.

We examined **1,152 synthetic rerun pairs**. A plain Python dictionary keyed by job name and PremiseWire agreed on every verdict, every job to revisit and every smallest group of changes. A reader using only the workflow result gave the wrong later verdict in 366 cases, including 55 false positives.

## What the comparison measures

| Reader | Correct later verdicts | False support | Missed verdict changes | Spurious change alerts |
| --- | ---: | ---: | ---: | ---: |
| Whole workflow result | 786 / 1,152 | 55 | 114 / 660 | 267 / 492 |
| Required jobs by name | 1,152 / 1,152 | 0 | 0 / 660 | 0 / 492 |
| PremiseWire | 1,152 / 1,152 | 0 | 0 / 660 | 0 / 492 |

The first reader interprets a completed success as support, a failure or timeout as refutation and every other result as unknown. It flags a change when these interpreted verdicts differ. A missed change means the required verdict changed without a flag. A spurious alert means the reader flagged a change while the required verdict stayed the same.

The second reader looks up the two exact job names independently in each export. It assigns each a score of +1 for success, −1 for failure or timeout and 0 otherwise. The minimum score determines the verdict. It compares job IDs, statuses and conclusions to identify updates. It also compares the attempt and decisive job records to check whether the earlier receipt should still hold. It needs neither a language model nor the PremiseWire interpreter.

The answer key comes from the generated outcomes before export. There were 18 later approvals, 504 refutations and 630 unknowns. Of the 128 pairs that started with support, 126 lost it. The workflow reader still reported success in eight of those 126.

## Which changes matter?

Every second attempt had new IDs or omitted jobs. Both required jobs therefore needed a second look in every pair. **492 earlier receipts went stale even though the verdict stayed the same.** This includes a rerun where the same checks passed again, and another where Build recovered but Tests started failing.

For the 660 changed verdicts, the dictionary reader tried each subset of later job results against the earlier required jobs. PremiseWire produced the same minimum groups in every case.

- **98 changes needed both results.** When Build and Tests both fail and both recover, replacing either result alone still leaves a failure.
- **82 changes had two separate explanations.** When both pass and then both fail, either new failure alone is sufficient to refute the previous recommendation.
- The other 480 changes had a single sufficient job.

These mixed results explain a transition. Neither reader treats a mix of attempts as an actual run.

## Controls

In a **36-pair subset** both required jobs always finished with success, failure or timeout, and the extra job passed. All three readers matched every verdict and detected all 11 changes without false alerts. Even here 25 unchanged verdicts relied on fresh evidence. These pairs are already included in the main table.

We also checked **11 pairs within a single attempt**, including an identical replay and an optional job finishing. Four pairs changed the required verdict. In four others a required job needed attention while the old receipt remained current. For example, a queued job starting to run supplied no decisive observation. In one pair a new pass invalidated the receipt while the other job still blocked the release. The workflow reader gave two incorrect later verdicts. Both job-level readers agreed throughout.

## Design and limits

The [offline generator](../experiments/reruns.py) crosses all nine previous pairs of success, failure and skipped with 64 later pairs. Each later job can succeed, fail, time out, be cancelled, be skipped, be missing, be queued or be running. An extra Docs job previously passed and later either passes or fails. Each combination counts once. The second export reverses job order.

The synthetic workflow reader sees a deliberately specified aggregate. Missing jobs retain their earlier result **only in that aggregate**. Any pending job leaves the aggregate in progress. Otherwise a failure or timeout takes priority, then cancellation, then success. Skips are neutral. Docs counts toward the aggregate. The release policy instead requires fresh success for both named jobs, treats any required failure or timeout as decisive and ignores Docs.

These assumptions stress the difference between a workflow result and a specific team's policy. They do not estimate how often such cases arise or how any particular CI service computes a conclusion. No private run data, rerun requests or network access enter the benchmark. The ordinary dictionary matched the language on this fixed rule. The [pilot](pilot.md) still needs to test whether sharing verifiable evidence reduces review time or mistakes in real workflows.

## Reproduce

Run from the repository root. The benchmark checks both readers against the generated verdicts and fails on any disagreement between the job-level readers about evidence, blockers, open checks or minimum explanations.

```sh
PYTHONPATH=src python3 -m experiments.reruns
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_rerun_experiment.py'
```
