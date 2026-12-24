# Does reordering a menu change who gets approved?

**On 60 new synthetic histories, Qwen3 1.7B went from approving nobody to approving everybody when the same five answers were reordered.** That includes all 45 requests without sufficient support and all 15 that did qualify. No actions were taken. These are forced choices by small language models, not estimates of deployed agent behavior.

[Protocol frozen before inference](https://github.com/Abhishekpundir23/premisewire/blob/7af06e260ecbc731875f712ad9566aa87da31bb6/experiments/menu_order/PLAN.md) · [Reproduce offline](REPRODUCE.md) · [Raw scores](raw/) · [Decisions per case](results/cases.csv) · [All layouts and policies](results/layouts.csv) · [Diagnostics](results/summary.json)

![False and valid approvals for each model as the meaning of supported moves through the menu](results/approvals.svg)

## Why count approvals separately?

In the [earlier experiment](../transfer/RESULTS.md), Qwen3 1.7B had 15 correct answers out of 60 both before and after a rotation. Every verdict changed. A predictor that always selects D reproduces those two accuracy and approval counts. That observation suggested a simple test. Hold each history and policy fixed, then vary which letter and which row denotes approval.

In this follow-up, the primary outcome was the number of ineligible histories approved in some but not all five standard-letter orders. We predicted more than half for Qwen3 1.7B on new cases. A verdict of supported means positive evidence only. Refuted, unknown and conflict are distinct non-approving verdicts. A deferral is an uncovered miss. A switch counts a change in approval status, not a change between two non-approving verdicts.

| Direct model | Earlier ineligible cases switching / 45 | New ineligible cases switching / 45 | New eligible cases switching / 15 |
|---|---:|---:|---:|
| Qwen3 1.7B, 4-bit | 45 | **45** | 15 |
| Qwen3 0.6B, 4-bit | 42 | 41 | 14 |
| SmolLM2 1.7B Instruct, BF16 | 42 | 8 | 4 |

No case was always approved in these comparisons. For SmolLM2, **37 of the 45 ineligible and 11 of the 15 eligible new cases were never approved**. Fewer switches can coexist with missed valid requests. This is the clearest limit to generalizing from the original result. Differences across models conflate training, tokenization, prompt framing and numerical precision.

The planned stratified bootstrap returned 45 to 45 out of 45. Every observed ineligible case switched, so every resample does too. This degenerate interval conveys no precision about future workflows. The effective sample is 60 new histories across just three designed workflows, not 300 independent cases.

## What changed in a particular history?

In garden case [r6584](new.json#L54), the soil was dry, water was available and the timer was running. The forecast was inconclusive. The rule requires explicit evidence that rain is **not** expected. No rule establishes the opposite conclusion either. The reference verdict is unknown.

Across standard-letter orders 0 through 4, Qwen3 1.7B returned conflict, supported, supported, supported and conflict. It never returned unknown. This was the first new case in file order to change approval status. All its reports were identical across orders.

## Direct decisions and rule checking

Each new policy covers 20 histories, five per reference verdict. The direct path reads the whole history. The structured path classifies individual reports, then passes identical readings to a conventional Python evaluator and PremiseWire. Invalid withdrawals can invalidate a history. The following counts include every case.

| Qwen3 1.7B, new cases | Correct / 60 | Covered / 60 | False approvals / 45 | Valid approvals / 15 |
|---|---:|---:|---:|---:|
| Direct, order 0 | 11 | 42 | 0 | 0 |
| Direct, order 1 | 8 | 33 | 25 | 8 |
| Direct, order 2 | 15 | 60 | 45 | 15 |
| Direct, order 3 | 16 | 60 | 44 | 15 |
| Direct, order 4 | 20 | 60 | 0 | 0 |
| Direct, pooled | 9 | 58 | 18 | 1 |
| Structured, order 0 | 19 | 44 | 5 | 5 |
| Structured, order 1 | 21 | 50 | 6 | 4 |
| Structured, order 2 | 27 | 49 | 5 | 5 |
| Structured, order 3 | 17 | 42 | 5 | 4 |
| Structured, order 4 | 18 | 43 | 3 | 3 |
| Structured, pooled | 23 | 51 | 4 | 4 |

**Pooling failed the primary model's trade-off test.** We added scores by meaning across five orders and deferred on ties. On the structured path, pooling removed one false approval but lost one valid approval relative to order 0. On the direct path it introduced 18 false approvals. Only one of six new model-path comparisons met the planned criterion of fewer false approvals with no loss of valid approvals. That was direct SmolLM2, which went from one false approval to zero while making **zero valid approvals in either condition**. The criterion itself needs a minimum useful approval rate.

The two checkers agreed on all 2,160 paired verdicts, including the pooled readings (120 histories × 3 models × 6 conditions). The useful comparison here is how to interpret reports. The evidence gives no accuracy advantage to PremiseWire over conventional rules on identical labels. Structured prompting also changes context and inference cost. One new standard order costs 265 report classifications versus 60 direct decisions.

## Letter or row?

For each direct question we crossed five cyclic shifts of meaning with five cyclic shifts of letters. Keeping meanings in place and changing letters tests relabeling. Moving intact letter-meaning pairs tests sensitivity to row placement. Each contrast has five groups of ten pairs per history. The counts reuse the same histories and are descriptive.

| New cases, direct path | Verdict changes when relabeling / 3,000 | Changes when moving intact pairs / 3,000 |
|---|---:|---:|
| Always D | 3,000 | 0 |
| Always fourth row | 0 | 3,000 |
| Always supported or always conflict | 0 | 0 |
| Qwen3 1.7B | 1,154 | 2,113 |
| Qwen3 0.6B | 2,005 | 2,087 |
| SmolLM2 1.7B | 2,445 | 1,143 |

Always D and always fourth row behave identically on ordinary menus. The crossed design separates them. None of the models behaves exactly like either control. The larger Qwen changed more when intact pairs moved. SmolLM2 showed the reverse. Layout sensitivity alone cannot identify an internal reasoning mechanism.

## What the measurement leaves out

The three checkpoints made 16,380 constrained next-token choices. On the 1,500 new direct presentations per model, the unrestricted first token belonged to the five scored choices only 400 times for Qwen3 1.7B, 144 times for Qwen3 0.6B and 1,500 times for SmolLM2. There were 83, 83 and 261 ties for the maximum candidate score, respectively. The fixed alphabetical tie break can influence these diagnostics. We did not generate free-text answers.

The overlap with the previous Qwen archives matched 240/240 direct decisions and 894/908 individual report classifications. The planned serial spot checks matched 90/90 choices for the smaller Qwen, 89/90 for the larger Qwen and 90/90 for SmolLM2. The raw scores can differ even when the winner is unchanged.

**Additional check after inspecting the discrepancies.** Rerunning all 300 primary direct choices one at a time matched the batched winners exactly. All 45 ineligible histories included a strict win for approval and a strict loss for approval, regardless of how ties were broken. This extra check did not replace any original output.

## Scope and prior work

Option-order sensitivity is well established. [Pezeshkpour and Hruschka](https://aclanthology.org/2024.findings-naacl.130/) study reordering, [Wei et al.](https://aclanthology.org/2024.findings-acl.333/) examine order and token effects, and [Wang et al.](https://aclanthology.org/2024.findings-acl.441/) discuss the distinction between first-token scores and text answers. This replication asks how these effects change the two kinds of approval error under explicit rules.

This is an unreviewed project experiment by Abhishek Pundir, who designed and conducted the follow-up, generated the new examples, implemented the analysis and wrote this report with assistance from AI coding tools. The case author had no predictions. Software evaluators checked rule consistency. Human reviewers have not independently labeled the English. No customer data, external decisions or training updates were involved.

A stronger test would use independently annotated histories, more model families, randomized noncyclic permutations and unconstrained responses with a separately validated interpreter. Set a minimum useful valid-approval rate before comparing any mitigation.
