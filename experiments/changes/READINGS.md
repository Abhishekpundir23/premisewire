# Would a correct final decision have protected the earlier steps?

In translation case `r1110`, the proofreader first reports incorrect quantities. A second report says the quantities match. Finally the proofreader withdraws the first report because it referred to a discarded draft. The reference policy supports delivery only after that withdrawal. With the smaller model’s primary readings, the same rules support delivery **two reports early**. Comparing only the final decision scores that case as correct.

## What we measured

This follow-up reuses the [two archived Qwen3 runs](../transfer/RESULTS.md) and their original prompt validation. It uses no new inference. For this analysis we assume recipients saw the reports in the listed order. Rotating the answer choices changes the prompt options, leaving the report order fixed. The original direct prompts asked for a final decision only.

Each row below uses the same 60 synthetic cases. Scores count entire cases, including abstentions and invalid readings in the denominator. The first two score columns count correct final answers. The remaining columns test the extracted readings.

| Model and choice order | Direct | Rules on readings | Every verdict | Every verdict and change type | Every label | Correct ending with earlier false support |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B primary | 15 | 22 | 13 | 10 | 8 | 3 |
| 0.6B rotated | 14 | 23 | 15 | 8 | 7 | 1 |
| 1.7B primary | 15 | 30 | 29 | 18 | 18 | 0 |
| 1.7B rotated | 15 | 30 | 27 | 19 | 19 | 0 |

For each valid extraction, we use [ordered changes](../../docs/changes.md) to reconstruct the answer at **each original report position**. An unclear report produces no event and keeps the previous answer. An invalid or abstaining history gets no credit, even at earlier steps. The four rows respectively have 8, 1, 16 and 12 such histories.

The three change types are a new verdict, changed evidence alone and no change. We compare types and statuses to reference readings. Matching these categories can still hide a wrong input label. We independently rerun the dictionary checker for each status and rebuild every receipt to check evidence changes.

The smaller model’s primary readings had nine incorrect timelines among 22 correct endings. Three of those nine supported an action at some earlier point where the reference did not. The larger model’s primary readings gave the correct sequence of answers in 29 cases, but only 18 matched the type of change throughout. A reviewer of case `r5579` would see only unknown answers under either reading. The model skipped two reports that should have supplied evidence.

## How to interpret this result

These are retrospective checks on small, fixed, four-bit local models, with overlapping synthetic cases and individual report prompts. They do not measure a live agent acting on its answers. The follow-up was designed after the predictions were available. The dictionary checker makes the same decisions on the same readings. Verifying a sequence can expose an early decision for review, but cannot establish that an agent interpreted the reports correctly.

From the repository root, run the following.

```sh
PYTHONPATH=src python3 -m experiments.changes.readings
PYTHONPATH=src python3 -m experiments.changes.readings --details
```

The detailed output with its final newline has SHA-256 `4eb9a3038bffac319bdbfd8810bb449d99655f904bf0485522a4d8b91d08de52`.
