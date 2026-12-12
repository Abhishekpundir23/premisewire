# Which question should an agent ask next?

On **405 simulated reviews**, choosing the next question after each answer took **945 questions** to reproduce all 405 four-state verdicts. A fixed dependency order took 1,035. Choosing the best fixed order separately for each workflow narrowed the gap to **18 questions**, a 1.9% saving. Much of the benefit came from skipping irrelevant questions and knowing when to stop.

## A case where no single answer settles the review

A delivery reviewer can ask about the route, a vendor receipt, a depot receipt and a transfer record. The goal starts unknown. Every possible answer to any single question leaves it unknown.

The planner asks about the route first. A direct delivery needs the vendor receipt. An indirect delivery needs the depot receipt. A receipt from the other location can also suffice with a recorded transfer. An inconclusive route answer leaves every proof blocked, so the reviewer stops with an unknown verdict. The agent can show why it asked about the route before it had either receipt. Given only a depot receipt, an indirect route establishes delivery and a direct route leaves it unknown.

## Results

Each workflow covers all 81 combinations of four inputs with three possible replies each. Figures are total questions across those combinations.

| Workflow | All open inputs | Dependency order | Best fixed order | Adaptive |
| --- | ---: | ---: | ---: | ---: |
| Release after review withdrawal | 324 | 195 | 195 | 195 |
| Refund with an exception | 324 | 213 | 168 | 168 |
| Delivery by either route | 324 | 192 | 192 | 183 |
| Listing with a disputed hold | 324 | 201 | 183 | 183 |
| Copy and image review | 324 | 234 | 225 | 216 |
| **Total** | **1,620** | **1,035** | **963** | **945** |

The adaptive strategy saved 41.7% against asking every open question and 8.7% against dependency order. It tied the best fixed order on three workflows. The symmetric release case gave every fixed order the same cost.

| Method | Questions | Removable in hindsight | Missed decisive conflicts | Stopped prematurely | Wrong verdicts | Unresolved goals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All open inputs | 1,620 | 871 | 0 | 0 | 0 | 223 |
| Missing only | 1,377 | — | 33 | 93 | 33 | 224 |
| Dependency order | 1,035 | 279 | 0 | 0 | 0 | 223 |
| Best fixed order | 963 | 211 | 0 | 0 | 0 | 223 |
| Adaptive | 945 | 185 | 0 | 0 | 0 | 223 |

Asking only about missing facts ignored conflicts. In 16 listing reviews it returned supported while full replay showed a conflict. In nine release and eight refund reviews it left a question open that full replay settled. In another 60 reviews its answer happened to match even though an unasked question could have changed it.

Full replay yielded 67 supported, 115 refuted, 174 unknown and 49 conflicted goals. **A stable result can still be unknown or conflicted.** Stability here means that no available answer can change that result in the current review. A later correction can reopen it.

## How to reproduce

From the repository root with Python 3.11 or newer, run the [experiment](../experiments/questions.py) and its [scoring tests](../tests/test_questions_experiment.py).

```sh
PYTHONPATH=src python3 experiments/questions.py
PYTHONPATH=src python3 -m unittest discover -s tests -p test_questions_experiment.py
```

The script prints deterministic JSON with the orders, outcomes, per-workflow scores and totals. The tests include a two-input conjunction and a repeated disagreement small enough to check by hand.

- **Answers.** Each input is initially unknown or disputed. It can become supported, become refuted or stay unchanged. An inconclusive answer costs one question and marks the input unavailable for this review. The simulator creates synthetic assertions for missing facts and withdraws every opposing live assertion through its own writer for resolved conflicts. The release example has two active assertions on each side of a disagreement. The planner receives only answers requested so far.
- **Reference verdict.** The benchmark replays each complete answer combination through ordinary event validation and forward evaluation. It checks that every input reached the intended state. The reference uses the same policy semantics as the planner and an independent calculation of when the remaining answers can matter.
- **Question order.** The dependency strategy walks rules depth first in canonical rule ID and premise order. The best fixed strategy evaluates all 24 permutations against the entire workflow and retains the cheapest. Both skip any input whose answer cannot affect the result under any assignment of the other unasked inputs. Both can stop once all compatible verdicts agree. The adaptive strategy uses `investigate` after each answer. The benchmark checks each recommendation for relevance, each stop against full replay and each initial cost forecast against the actual question count.
- **Scoring.** A premature stop leaves multiple verdicts possible. A wrong answer differs from the full replay verdict. A missed decisive conflict is an unasked dispute whose resolution changes that verdict with every other answer fixed. An unresolved goal is unknown or conflicted.
- **Hindsight.** For each complete strategy, the benchmark finds the smallest subset of its collected answers that still guarantees the verdict. All other questions are removable in hindsight. The missing-only strategy sometimes lacks sufficient answers, so it receives no such score. Allowing a reviewer to select from *all* replies with advance knowledge gives a lower bound of 749 questions. The JSON field `excess` measures questions above this theoretical bound.

These five synthetic policies use independent, equally likely replies and equal question costs. One resolution can require several people or withdrawals. The measurements count questions only. They do not establish savings in elapsed time, model calls or money, nor do they evaluate the bounded planner on larger cases. A pilot should measure source availability and actual review effort before adopting this ranking.
