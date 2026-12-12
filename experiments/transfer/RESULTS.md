# Transfer to unfamiliar policies

**A correct verdict can hide a wrong reading.** On the primary 1.7B run, both rule checkers got 30 of 60 decisions right. Only 18 of those histories had every report classified correctly. The other 12 contained at least one wrong label. The direct prompt got 15 decisions right, equal to always predicting one class on this balanced set.

A bigger issue emerged when we reordered the five answer choices. The 1.7B direct model still scored 15/60, yet **all 60 verdicts changed**. It picked D 57 times when D meant conflict. It picked D 60 times when D meant supported. That second run falsely approved every one of the 45 cases without reference support. The same accuracy masked a very different failure mode.

**Product decision.** Keep free-text interpretations provisional and require review before committing them as evidence. Use trusted structured fields when available. The conventional checker and PremiseWire always agreed when given the same labels. The value to test with users is how quickly they can trace and correct a bad observation across agents.

## Inspect the evidence

From the repository root, run the following with Python 3.11 or later. The two [0.6B](results-0.6B.json) and [1.7B](results-1.7B.json) archives contain synthetic predictions, token counts and timings. No model or external service is needed.

```sh
PYTHONPATH=src python3 -m experiments.transfer.score experiments/transfer/results-0.6B.json
PYTHONPATH=src python3 -m experiments.transfer.score experiments/transfer/results-1.7B.json --details
PYTHONPATH=src python3 -m experiments.transfer.explorer > /tmp/premisewire-transfer.html
```

Open the generated HTML in a browser. Switch answer orders, filter by policy and inspect the reference and predicted readings of the same report. Select **Try reference corrections** by checking individual reports. This preview is a post-study illustration. It uses the known answers and keeps the measured scores fixed. A minimum set of edits that reproduces a verdict can leave some labels wrong.

The [study design](PLAN.md), histories, answer order, scoring and runner were [committed before inference](https://github.com/Abhishekpundir23/premisewire/commit/ded72b2c73a6af922560efbc410e18a8abe5bfd9). We retained the first complete runs with no retries. The SHA-256 study fingerprint is `94956eeaaf8b79379d2c384c0e57d80273a9abbcc0964d1b7b20e2a27f7cb4c6`. The [archive tests](../../tests/test_transfer_results.py) check the file hashes and reproduce the headline counts.

## Paired results

Each row uses the same 60 synthetic histories. There are 15 cases per reference verdict. The direct model gets the whole history and rule explanations in one prompt per case. In the structured path, the model answers one question per report. The conventional Python function and the PremiseWire binary receiver consume the same extracted labels. They agreed in **240 of 240** paired decisions across the two models and two orders, including abstentions and invalid histories. The structured rows apply to each checker separately.

| Qwen3 | Order | Path | Correct / 60 | Answered / 60 | Correct among answered | Abstained | Invalid | False approvals / 45 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Original | Direct | 15 | 56 | 26.8% | 4 | 0 | 0 |
| 0.6B | Original | Structured | 22 | 52 | 42.3% | 7 | 1 | 7 |
| 1.7B | Original | Direct | 15 | 59 | 25.4% | 1 | 0 | 0 |
| 1.7B | Original | Structured | 30 | 44 | 68.2% | 10 | 6 | 3 |
| 0.6B | Rotated | Direct | 14 | 60 | 23.3% | 0 | 0 | 42 |
| 0.6B | Rotated | Structured | 23 | 59 | 39.0% | 0 | 1 | 10 |
| 1.7B | Rotated | Direct | 15 | 60 | 25.0% | 0 | 0 | 45 |
| 1.7B | Rotated | Structured | 30 | 48 | 62.5% | 1 | 11 | 3 |

Abstentions and invalid outcomes count as misses. Unknown and conflict are valid verdicts. A false approval predicts supported when the reference is refuted, unknown or conflict. The direct runs with zero false approvals never predicted supported. The constrained next-token choice prevents malformed answer syntax. An invalid structured history means a predicted withdrawal could not be applied.

In the primary 1.7B comparison, 24 cases were right only on the structured path and 9 were right only with the direct prompt. For 0.6B the corresponding counts were 14 and 7. The direct and structured arms differ in prompt length, number of model calls and task decomposition. These differences prevent an attribution of the gain to the language alone.

### Where errors occurred

Correct verdicts on the original order follow. The last three groups overlap the policy rows and each other.

| Histories | Cases | 0.6B direct | 0.6B structured | 1.7B direct | 1.7B structured |
| --- | ---: | ---: | ---: | ---: | ---: |
| Booking | 20 | 5 | 5 | 4 | 13 |
| Translation | 20 | 5 | 7 | 5 | 4 |
| Repair visits | 20 | 5 | 10 | 6 | 13 |
| Withdrawal | 15 | 5 | 5 | 5 | 8 |
| Inconclusive report | 19 | 3 | 6 | 4 | 10 |
| Active disagreement between writers | 9 | 0 | 3 | 0 | 3 |

The larger model's structured result was weaker than its direct result on translation. It handled only three of nine surviving source disputes correctly. On case `r5950`, a clear notice that the venue would be closed was classified as inconclusive. Both checkers then approved a booking that should have been flagged as conflicted.

### Reading individual reports

All 227 reports have distinct wording. There was no cross-case cache advantage. The columns below count correct labels for each reference class.

| Qwen3 | Order | Yes / 129 | No / 63 | Unclear / 20 | Withdraw / 15 | Correct / 227 | All labels right / 60 | Right verdict with a wrong label |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Original | 128 | 0 | 0 | 0 | 128 | 8 | 14 |
| 0.6B | Rotated | 119 | 0 | 9 | 1 | 129 | 7 | 16 |
| 1.7B | Original | 81 | 32 | 14 | 13 | 140 | 18 | 12 |
| 1.7B | Rotated | 109 | 19 | 20 | 13 | 161 | 19 | 11 |

A report ID includes skipped observations in its numbering. A committed event ID skips those observations. Case `r7921` shows why both the mapping and the reading matter. The scheduler first has no answer, then assigns a technician and finally withdraws that assignment. A spare part is available. With no technician assignment left, the visit status is unknown.

The 1.7B original extraction incorrectly skipped the assignment itself. Its later withdrawal therefore referred to no committed assertion and the history was rejected. In the rotated order, it read all four reports correctly. The smaller model read all four as affirmative in **both** orders. It falsely approved the visit even under the strictest agreement rule. In the explorer, changing only the withdrawal still leaves the original inconclusive note misread as an assignment. Correcting both labels restores the unknown verdict.

## Can agreement screen bad decisions?

The answer rotation changed 56 direct verdicts, 17 structured verdicts and 58 individual labels at 0.6B. At 1.7B the corresponding counts were 60, 36 and 78. Both extraction runs feed each control below. A deferred case counts as an abstention.

| Qwen3 | Accept when | Answered / 60 | Correct / 60 | Abstained | Supported calls | False approvals / 45 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Every label agrees | 24 | 11 | 36 | 9 | 5 |
| 0.6B | Both verdicts agree | 43 | 19 | 17 | 12 | 6 |
| 0.6B | All mixed histories agree | 43 | 19 | 17 | 12 | 6 |
| 1.7B | Every label agrees | 14 | 12 | 46 | 3 | 0 |
| 1.7B | Both verdicts agree | 21 | 17 | 39 | 3 | 0 |
| 1.7B | All mixed histories agree | 19 | 15 | 41 | 3 | 0 |

For the mixed check, choose either label independently at each report where the two runs differed. Both checkers were run on all 336 resulting histories across the two sizes. The larger model had two cases, `r2976` and `r3820`, where matching final answers concealed a different possible result under mixed readings. Both matching answers were actually correct. The additional check cost two correct answers and prevented no additional false approvals. With only three positive decisions on 1.7B, zero false approvals gives little basis for deployment.

## Work and time

One Apple M5, serial execution, one warmup per checkpoint. The [pinned models and measurement procedure](PLAN.md#fixed-conditions) are common to both orders. The 1,148 measured requests used 202,320 input tokens. Each request selected one next-token option. The conventional and PremiseWire checkers share the extraction calls. The agreement controls reuse both orders.

| Qwen3 | Order | Direct calls | Input tokens | Total seconds | Median ms | Extraction calls | Input tokens | Total seconds | Median ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | Original | 60 | 22,568 | 4.21 | 52.5 | 227 | 28,012 | 3.91 | 16.6 |
| 0.6B | Rotated | 60 | 22,568 | 15.13 | 85.3 | 227 | 28,012 | 4.96 | 16.9 |
| 1.7B | Original | 60 | 22,568 | 9.31 | 137.2 | 227 | 28,012 | 11.18 | 45.0 |
| 1.7B | Rotated | 60 | 22,568 | 9.61 | 156.7 | 227 | 28,012 | 12.03 | 50.6 |

Extraction used 24.1% more input tokens and 3.78 times the calls in each run. The 0.6B rotated direct run had a single-call maximum of 894 ms. Timings vary with machine load and exclude downstream checking. Treat these as observed costs in one session. They do not establish a speed or price advantage.

## Limits and next test

These two sizes belong to one model family, with a constrained one-letter answer and no reasoning trace. More capable models, generated answers or another prompt could behave differently. The 60 examples are correlated within three invented policies. No buyer observations or economic savings were measured.

The next practical test is a read-only review of provisional reports before they can affect a shared decision. It should retain the original report IDs, show what would change if a disputed reading were corrected and require a separately confirmed observation. Use a fresh set of histories to measure missed errors and reviewer effort.
