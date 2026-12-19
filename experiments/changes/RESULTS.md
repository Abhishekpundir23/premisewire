# What did the receiving agent see?

Suppose a dispatcher saves a plan for a repair visit. The depot has the part and a technician is assigned. Inventory then disputes the shelf stock. A driver also reports carrying the part. The visit is supported both before and after delivery.

In case `r3876`, if inventory arrives first, the agent briefly lacks a reliable source for the part. Its answer goes from supported to unknown and back to supported. If the driver arrives first, the answer stays supported throughout. Both messages change the evidence. The two final receipts are identical. A dispatcher with an arrival log can recover the observed sequence. Without one, the honest answer to “did support lapse?” is **sometimes**, with one example on each side.

## How often do shortcuts get the wrong answer?

We used the [60 synthetic scheduling, translation and repair histories](../transfer/cases.json) with fixed readings. Unclear readings emit no event. Each writer keeps its own order. We imposed no timing constraints between writers. We started once from empty and then from every distinct nonempty combination of writer prefixes that left at least one event to deliver. At each start we counted each legal remaining order once, regardless of how many ways the starting point could have been reached.

For **453 saved openings** there were **1,222** remaining orders. Each row below scores a separate yes or no question on each of these orders. For “endpoints” we treated the opening and closing receipts as a single step. For “sorted” we delivered each writer's messages together in alphabetical order by writer, then used that answer for every delivery of the same messages.

| Question | Yes in full replay | Endpoints missed | Endpoints extra | Sorted missed | Sorted extra |
| --- | ---: | ---: | ---: | ---: | ---: |
| Did the verdict change? | 998 | 45 | 0 | 17 | 12 |
| Did a verdict return after a change? | 158 | 158 | 0 | 83 | 31 |
| Was there a conflict? | 635 | 31 | 0 | 0 | 24 |
| Did any step change evidence alone? | 1,030 | 783 | 17 | 21 | 17 |

A return includes a return to unknown or to any intermediate verdict. Two points alone cannot establish a return. Conflict includes either endpoint. An evidence-only step changes the active facts behind the goal while keeping the same answer. A different step on the same path can change the verdict. In the dispatcher example, the endpoint shortcut wrongly reports an evidence-only step on the path where both messages change the verdict.

With the actual order supplied, the [change query](../../src/premisewire/changes.py) matched every step and all four answers in every replay. With only the two snapshots, it matched the exact counts and the first example order for each possible answer. The verdict returned in **all** orders for 18 saved openings, in **some** orders for 47 and in **none** for 388. The corresponding counts from empty were 6, 14 and 40.

## What was checked?

The [reference](oracle.py) rebuilds an ordinary receipt at the opening and after every event. It also checks each verdict with a [separate recursive evaluator](../transfer/checkers.py) and each receipt's fact IDs against an independently maintained set of active observations. It enumerates legal orders by filtering permutations of up to six messages. We compare complete reports including both snapshot digests, event classifications and the first matching and nonmatching examples in writer order.

| Work across cases | Empty opening | Saved opening |
| --- | ---: | ---: |
| Distinct openings | 60 | 453 |
| Remaining orders | 647 | 1,222 |
| Event deliveries across orders | 2,911 | 3,612 |
| Receipts rebuilt across orders | 3,558 | 4,834 |
| Distinct positions summed over openings | 573 | 1,993 |
| Single-message transitions between positions | 916 | 2,226 |
| Input events across rebuilt receipts | 8,377 | 15,466 |
| Input events across ordered queries | 2,911 | 7,734 |

At saved openings the full replay reads 4.28 input events per delivery on average. The ordered query receives 2.14, counting the two complete snapshots once per order. A receiver maintaining incremental state may require less work. The query over all orders can reuse a position while tracking different prior answers there. Position counts alone do not measure runtime or memory.

| Serialized bytes | Empty opening | Saved opening |
| --- | ---: | ---: |
| Binary evidence since opening, once per window | 14,383 | 106,462 |
| Pair of endpoint receipts, once per window | 33,782 | 341,230 |
| Report covering all orders, once per window | 47,846 | 325,607 |
| Input order IDs, once per order | 35,737 | 44,745 |
| Ordered report, once per order | 714,597 | 1,143,544 |
| Receipt sequence, once per order | 1,167,453 | 1,837,726 |

The evidence uses a PWB1 packet relative to the saved cursor. Other counts use canonical UTF-8 JSON, with arrays for receipts and order IDs. At saved openings the order IDs average 12.39 bytes per delivered event. Reports require the two trusted snapshots to verify. Receipt sequences include individual fact fingerprints. The different representations serve different purposes. Counts exclude policy distribution, local snapshots, transport and compression.

## Four writers correcting a meeting

A [separate fixture](scenarios.py) gives each of four senders four messages. The calendar, desk and host each assert a necessary condition, withdraw it, reassert it and reaffirm it. The venue issues and withdraws a closure twice.

The query covered **63,063,000** possible orders using 625 positions. All orders end supported. In 49,718,598 orders a conflict appears and in 13,344,402 it never appears. Each venue message changes the negative side of the answer, forcing at least five runs over just four possible verdicts. Some verdict must therefore recur. The final report occupies 1,472 bytes.

An [independent count](stress.py) places the three supporting writers in 34,650 legal orders. For each, the four venue messages can be inserted into the 13 gaps in 1,820 ways. Grouping equivalent sets of gaps lets us count intersections between support and closure directly. We replay the first examples with and without a conflict.

These counts describe possibilities under fixed rules. They give no probability for any delivery, and the repeated uses of each case are dependent. The number of positions can grow exponentially with the number of writers. The fixture establishes neither typical latency nor customer impact.

## Reproduce

From the repository root on Python 3.11–3.14, run the following commands. No model or network access is needed.

```sh
export PYTHONPATH=src
python3 -m experiments.changes
python3 -m experiments.changes --details
python3 -m experiments.changes.timing
python3 -m unittest discover -s tests -p test_changes_study.py
```

The detailed output including its trailing newline has SHA-256 `913b0a3ee08c2adca24396e05da598f3f26e58c13252a753c04ea53a8120ec88`.

The optional [timing command](timing.py) runs a warm-up and three timed sweeps with rotating method order. It reports all samples and medians as wall nanoseconds for each whole group. Compare `endpoints`, `replay` and `ordered` per remaining order, and `exhaustive` and `all` per opening. The first two rebuild ordinary receipts at both endpoints or at every step respectively. Exhaustive replay groups the full receipt walks by opening to count outcomes and select witnesses. The receipt paths pay for a full evaluation and individual fact fingerprints. These measurements compare existing APIs on tiny histories. Faster application-specific checks may keep incremental state. Fixture construction, order enumeration, I/O and correctness comparisons are outside the clock.
