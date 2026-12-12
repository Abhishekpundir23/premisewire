# How much of an AI draft needs inspection?

Across 60 synthetic histories, the recommended order needed **177 of 227 reports** to identify the verdict given perfect answers. Checking the earlier report behind each confirmed withdrawal raised the count to **192 of 227**. This second approach still left mistakes in unchecked labels. A decision about one goal does not certify the report history.

This retrospective reuses the [frozen transfer study](../experiments/transfer/RESULTS.md). The same 60 histories were read by two model sizes in two answer orders. The four runs give 240 drafts and 908 proposed readings, with only 60 distinct histories. Each ordering strategy asks the same questions across the four runs because it depends on the policy, report identities, subjects and replies. Model guesses only affect the initial verdict, the preview and which mistakes remain.

## Cost and coverage

The archived rule checkers returned 105 correct verdicts, 98 wrong verdicts, 19 invalid histories and 18 abstentions. All five inspection strategies recovered every reference verdict, including all 98 decision changes. We counted each distinct requested report once per draft. The table totals all four runs.

| Strategy | Inspections | Unchecked withdrawal targets | Wrong readings skipped / 350 | Mixed previews without a verdict |
| --- | ---: | ---: | ---: | ---: |
| Read every report | 908 | 0 | 0 | 0 |
| Source order | 832 | 0 | 17 | 3 |
| Newest first | 808 | 24 | 55 | 13 |
| Recommended order | 708 | 60 | 89 | 28 |
| Recommended, then check targets | 768 | 0 | 59 | 9 |

The source, newest and recommended strategies stop when **all valid completions** yield one verdict. A confirmed withdrawal constrains its target to have been an active assertion. The last row additionally reads every outstanding target in `requires_assertion`. This reduces the saving against full inspection from 22.0% to 15.4%. For source documents of uncertain quality, inspect the targets too. A mistaken reference can invalidate the assumption.

The preview combines reviewer choices with the remaining model guesses. Even with a settled verdict, those guesses can contain invalid withdrawals or abstentions, leaving the preview empty. Of the 89 wrong readings skipped in the recommended order, 16 occurred in initially invalid drafts and 13 in drafts initially scored as abstentions. An abstaining label counts as a wrong reading because every reference label was known. A complete audit still requires checking every report.

## When one correction is insufficient

Of 23 false approvals, **four remained supported after every individual correction tried alone**. For six of the 23, no single correction reproduced the reference verdict. For example, in repair case `r7921`, the smaller model mistook an inconclusive schedule update and a withdrawal for affirmative reports in both answer orders. Fixing either alone left another apparent assignment. Fixing both restored the unknown verdict.

## Reproduce offline

```sh
PYTHONPATH=src python3 -m experiments.review.transfer
```

The [runner](../experiments/review/transfer.py) reconstructs the frozen prompts and scores, checks each initial verdict against both archived methods and binds each draft to the original policy with no committed events. It preserves report IDs and supplies a qualified target only for a withdrawal. Model abstentions become unresolved proposals awaiting inspection. In two cases (`r1110` and `r3065`, primary 1.7B), a proposed withdrawal targeted a report where the model abstained. The frozen checker skipped those reports and counted the histories invalid. Review holds the targets open. Both paths withhold a verdict.

A simulated reviewer returns the reference label only for the report requested. The separate single-correction diagnostic uses the answer key after the review simulation. These counts assume perfect replies and known source metadata. They measure neither human time nor accuracy in deployment. The [new synthetic workflows](review-results.md) separately test unavailable writers.
