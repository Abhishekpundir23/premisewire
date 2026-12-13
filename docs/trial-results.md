# What a paired review can measure

Two review methods can each have 13 scored answers yet share only 12 scored cases. A difference in reviewer speed can look like a method effect. These checks exercise the [paired workflow](trial.md) before involving any customers. No humans were timed.

## Test the denominators

The [scripted study](../experiments/trial.py) uses the [same synthetic pilot](pilot-results.md) with 18 eligible comparisons across nine runs. Two further comparisons with mismatched identities remain excluded. The independent answer key was written for those fixtures. Two scripts submit answers under the manual and assisted assignments. They deliberately produce known outcomes, so their error counts cannot establish that assistance helps people.

| Script | Complete references | Both answered | Disagreements | Pairs scored | Manual errors on those pairs | Assisted errors on those pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Both follow the fixture key | 18 | 18 | 0 | 18 | 0 | 0 |
| One reuses the old answer | 18 | 18 | 14 | 18 | 14 | 0 |
| Missing inputs and corrections | 15 | 15 | 10 | 12 | 9 | 1 |

In the second script, the manual role reuses the earlier verdict and assumes the receipt is current. The assisted role follows the fixture key. The shortcut makes ten verdict errors and 14 citation errors across 14 pairs. Three of its five positive predictions are wrong.

The third script starts with the same shortcut. Two manual revisions fix errors. One assisted revision changes a correct answer to a wrong one. A repeated identical answer costs another attempt without counting as a revision. Each method has one skipped and one untouched case. With a missing reference and two partial references, the manual role has 10 errors in 13 scored answers and the assisted role has one in 13. Comparing only the 12 common cases removes one manual error.

A one-millisecond placeholder marks the presence of a duration in the JSON study. Missing clocks on a prior skip and an earlier answer make those totals incomplete. Exactly 13 pairs retain both duration fields in the third script. All medians and percentage estimates remain null. The [HTML demonstration](trial.md#try-a-worked-example) removes the placeholders entirely.

## Check workload balance

The [allocation check](../experiments/allocation.py) enumerates the integer partitions of each total from one through 30 cases. Each partition is one possible set of run sizes in a split. The production allocator keeps each run intact, balances run counts within one and then minimizes the case-count gap. An independent calculation uses bits to record every reachable case count for a given number of runs. It checks one reproducible ordering per partition.

| Smallest possible gap in case counts at balanced run counts | Run-size combinations |
| --- | ---: |
| Zero | 9,002 |
| One | 8,750 |
| Two or more | 10,876 |
| Total checked | 28,628 |

Every allocation attained the minimum gap. These combinations are equally counted mathematical examples. Their frequencies do not describe how often an actual workflow will have uneven groups.

### How a false speedup appears

In the combined fictional sample the left reviewer has eight manual and ten assisted cases. The right reviewer has ten manual and eight assisted cases. Suppose the left person always needs one unit of time and the right always needs two, regardless of method. The manual median is two and the assisted median is one. That appears to cut time in half even though the method changes nobody's speed.

For this reason, the report withholds percentage change when timed manual counts differ across reviewers. Workload and coverage by reviewer stay visible. The [arithmetic tests](../tests/test_trial.py) cover one-sided timing, unequal counts, corrected answers, fractional medians and a negative reduction. Equal counts still leave case mix, order and learning effects. A two-person trial can inform a follow-up study, but cannot establish population-wide savings.

## Reproduce

From the checkout, write the study, workload check and standalone example to local files.

```sh
PYTHONPATH=src python3 -m experiments.trial --details > trial.json
PYTHONPATH=src python3 -m experiments.allocation > allocation.json
PYTHONPATH=src python3 -m experiments.trial --demo > paired.html
```

The detailed study SHA-256 is `75007a19befcb1906253534eb127bb360b58d3df68a888def85bd838241ce51d`. The allocation result SHA-256 is `116f38b001b6df864eb947893ffcfe81aaa746e8244a987baf90d265140556cc`. Both include the final LF.

## Separate project workflow check

A local replay used 40 saved observations from 11 successful project CI runs. The 29 adjacent comparisons were assigned across two script aliases. One had 15 manual cases across six runs, the other had 14 across five. In the manual role the script directly compared required job observations. In the assisted role it consumed the suggestion. The readers agreed on all 29 cases. Node.js independently checked the 29 underlying comparisons. The operator also tested restoring a saved prefix.

No reference labels or timings were supplied for these histories. They cover successful runs within a single attempt. This checks the software on real saved records, without establishing correctness on failed workflows or predicting reviewer behavior. Raw records and downloads stay outside the repository.
