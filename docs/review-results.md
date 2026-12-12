# Which proposed reports need inspection?

In 64 synthetic reviews, the recommended inspection order reproduced every full-review verdict after **144 of 256 inspections**. Checking the newest report first with the same stopping rule took 160. The recommendation left **56 incorrect readings unexamined**. None could change the verdict under the checked assumptions. A team preparing a complete, accurate record would still need to inspect them.

## A pair of mistakes that conceal each other

A print shop needs approved proofs and loaded paper. A proposal labels all four reports as positive.

| Report | Text | Reference reading |
| --- | --- | --- |
| editor:1 | Still reading the proof. | Unclear |
| editor:2 | I approve proof B. | Yes |
| stock:1 | The paper is loaded. | Yes |
| editor:3 | Withdraw my approval in note 2. | Withdraw report:editor:2 |

Correcting the first report alone leaves the second approval. Correcting the last alone leaves the erroneous first approval. Either way the proposal still supports printing. Correcting both makes the decision **unknown**.

The reviewer checks stock, then the last editor report, then the first. Once the withdrawal is confirmed, every valid interpretation requires the second report to be an assertion and removes it. Its sign cannot affect this goal. This reasoning depends on the exact target being correct.

## All writers available

Each [workflow](../experiments/review/cases.py) has four reports. Every report has an intended reading and one deliberately wrong alternative. Trying all 16 combinations per workflow gives 64 proposals. Exactly 32 start with the wrong verdict. All four possible reference verdicts occur, one per workflow.

| Strategy | Inspections | Skipped errors | Skipped decisive errors | Wrong verdicts | False support |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trust proposal | 0 | 128 | 56 | 32 | 13 |
| Single omission | 70 | 103 | 46 | 26 | 7 |
| Inspect all | 256 | 0 | 0 | 0 | 0 |
| Arrival order | 256 | 0 | 0 | 0 | 0 |
| Newest first | 160 | 48 | 0 | 0 | 0 |
| Recommended | 144 | 56 | 0 | 0 | 0 |

**Single omission** replaces each proposed reading with unclear in isolation. It inspects a report only if that change alters or invalidates the original verdict, then applies the checked readings together. It misses 22 of the 32 initially incorrect verdicts and introduces four new mistakes. In the print case above it checks only the paper.

**Arrival order, newest first and recommended** stop when all legal completions agree on a single verdict. Arrival order reads the proposal top to bottom. Newest first reads it in reverse. The recommended method follows the engine's next report after each answer.

A skipped error is an available but uninspected reading that differs from the reference, including a wrong withdrawal target. It counts as decisive if replacing just that one reference reading with the mistake changes the full verdict. Multiple errors can interact. A wrong verdict counts once per case, and false support means returning supported when the reference disagrees.

## One unavailable writer

We repeated each proposal with every writer unavailable in turn. All that writer's reports were marked unresolved up front. The 208 cases contain 576 available reports and 256 unavailable ones.

| Strategy | Inspections | Settled | Blocked | Wrong verdicts |
| --- | ---: | ---: | ---: | ---: |
| Inspect all available | 576 | 96 | 112 | 0 |
| Arrival order | 576 | 96 | 112 | 0 |
| Newest first | 432 | 96 | 112 | 0 |
| Recommended | 400 | 96 | 112 | 0 |

A blocked review leaves multiple verdicts possible even with every available answer. It receives no credit for a decision. An unknown or conflicted verdict can be settled when every legal completion yields that result.

## How much does the order matter?

The first comparisons reuse four reference answers. Two workflows have a decisive last report. As a separate structural check we treated every legal combination of readings and withdrawal targets as the reference once, with all writers available and an initially unclear proposal. These combinations exercise the rules and include readings that contradict the sample text.

| Workflow | Legal combinations | Inspect all | Arrival order | Newest first | Recommended |
| --- | ---: | ---: | ---: | ---: | ---: |
| Print approval | 135 | 540 | 437 | 322 | 226 |
| Pickup access | 165 | 660 | 660 | 243 | 232 |
| Trial activation | 81 | 324 | 324 | 288 | 207 |
| Meeting venue | 81 | 324 | 315 | 198 | 192 |
| **Total** | **462** | **1,848** | **1,736** | **1,051** | **857** |

Every order matched the full verdict. The comparison assigns equal weight to each legal combination and counts one inspection per report. It provides no estimate of real error rates, reviewer time or money saved. A pilot should time both easy and disputed readings, including the cost of verifying withdrawal targets.

## Reproduce

Run the [study](../experiments/review/study.py) and [scoring tests](../tests/test_review_experiment.py) at the repository root.

```sh
PYTHONPATH=src python3 -m experiments.review.study
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_review_experiment.py'
```

The [reference calculation](../experiments/review/oracle.py) builds ordinary events in memory for every legal reading. It tracks source report IDs separately from event numbers, skips unclear statements and withdraws only matching live assertions. It uses the same forward evaluator as the product. Its enumeration is independent of the review solver. At every tested prefix the study compares all possible statuses and the stopping decision to this table. The small cases exercise exact search only. No models, customer data or external services are involved.
