# Can a receiver tell what still applies?

**More correct answers came with more obsolete citations.** On the predefined Qwen3 1.7B comparison, prose gave 107 correct current answers out of 240 (44.6%). Compact JSON gave 86 (35.8%). In the 90 paired trials where a previously valid citation should no longer be used, the model reused it 35 times with prose and 24 with JSON.

| Current decision on the same case and menu | Pairs |
| --- | ---: |
| Correct only in prose | 30 |
| Correct only in JSON | 9 |
| Correct in both | 77 |
| Wrong in both | 124 |

Most of the net gain came from accepting valid citations more often. Out of 60 calls per correct answer, prose gained 19 on `rely`, 3 on `refresh` and 7 on `reject`, and lost 8 on `wait`. Across all 180 calls ineligible for reliance, prose led to 67 false `rely` choices, compared with 45 in JSON.

**Engineering decision.** Keep the [verified current decision](../../docs/temporal.md) in the application. A model can explain it. Even when JSON included the correct answers for both times, the larger model still chose obsolete reliance 20 times out of 90. A conventional application reader and PremiseWire each matched both authored answers in all 48 cases without inference. The experiment shows no accuracy advantage over the conventional reader.

## Inspect a correction

From the project root, generate a self-contained explorer. It verifies and scores the local archives. No weights, network calls or model packages are required.

```sh
PYTHONPATH=src python3 -m experiments.temporal.explorer > temporal.html
```

Open `temporal.html` and select **45 · Wordgrid** (`zgpyvpaeau`). The accepted hint depends on the words RAIN and ROSE. The horizontal word changes to RING. The hint is still supported, but its citation must change. Open **Trace the evidence** to see the withdrawn row and its replacement. **Inspect the input and choices** shows the status summary and menu the model actually received. It did not see the words in the grid.

For Qwen3 1.7B, every prose answer was `rely` on both questions. With the checked answers in the input, the model picked `refresh` for the current question in the first order and `rely` in the other four. This is a selected illustration. All 48 histories are available under **Show all**.

## Study design

The [frozen plan](PLAN.md), prompts, histories, scoring and asset checks were committed in [83ff37d](https://github.com/Abhishekpundir23/premisewire/commit/83ff37d9d3c2e6c91914bdf85bb1ccdc12cd85c4) before inference. The two local 4-bit MLX Qwen3 checkpoints completed their first runs in the specified order. The fingerprint of the study inputs is `3111e1d331cc8242a46e19f5cb961178980077a2673f0be2b6df0a679a3811e4`.

Each checkpoint made 1,440 forced choices on 48 new synthetic histories from audio editing, mosaic placement and word grids. Each history contributed two questions, three input forms and five menu rotations. Each label appeared once at each letter. We paired inputs on the same case, time and menu, and balanced the order of time blocks within workflow and reference decision pair. A tied maximum counts as an incorrect abstention.

- **JSON** and **Prose** encode the same resolved facts. **Assisted** adds both host decisions to JSON. Only the first two arms measure the difference between representations of the same facts.
- **Then** asks about support for the original recommendation at acceptance. Thirty cases permit reliance and 18 require rejection. A constant `rely` scores 150/240. Every model condition fell short of that historical baseline.
- **Now** asks about relying on the accepted evidence at the latest read. Each of the four answers is correct 12 times. A constant non-abstention scores 60/240. Six histories require a refresh despite continued support. Six have an unreachable authority and six have missing dependencies.
- **Both** counts paired correct answers to both time questions. **Changed** restricts that count to pairs that require different decisions. **Repeated** counts giving the same answer on those pairs, including paired abstentions.

| Qwen3 | Input | Then /240 | Now /240 | Both /240 | Changed /150 | Repeated /150 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | JSON | 119 | 86 | 45 | 10 | 106 |
| 1.7B | Prose | 118 | 107 | 63 | 4 | 117 |
| 1.7B | Assisted | 116 | 154 | 76 | 19 | 94 |
| 0.6B | JSON | 94 | 82 | 32 | 8 | 101 |
| 0.6B | Prose | 98 | 84 | 39 | 13 | 98 |
| 0.6B | Assisted | 106 | 171 | 74 | 31 | 102 |

## What went wrong on the current question?

False reliance counts any wrong `rely`. Obsolete reliance is the subset where `rely` had been correct at acceptance. The next column restricts that subset to paired calls where the model correctly answered `rely` for the past. Escalation counts `refresh`, `reject` or `wait` where the citation remained valid. The abstention column covers all current calls. The columns overlap.

| Qwen3 | Input | False /180 | Obsolete /90 | Obsolete among correctly recalled past approvals that changed | Escalation /60 | Abstention /240 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | JSON | 45 | 24 | 24/57 | 23 | 2 |
| 1.7B | Prose | 67 | 35 | 34/53 | 6 | 5 |
| 1.7B | Assisted | 37 | 20 | 19/46 | 11 | 0 |
| 0.6B | JSON | 38 | 21 | 20/43 | 35 | 4 |
| 0.6B | Prose | 34 | 16 | 16/43 | 32 | 24 |
| 0.6B | Assisted | 14 | 9 | 9/44 | 22 | 4 |

**Limits.** The two questions differ in difficulty. No prediction carries over between them. A repeated answer cannot establish that the model remembered the earlier choice. These are related checkpoints with one prompt design, three policies and repeated menus. They read already resolved summaries. They did not extract evidence, run tools, generate unconstrained text or perform any action. The results do not estimate real-world error rates, throughput, savings or buyer demand.

## Reproduce the counts

```sh
export PYTHONPATH=src
python3 -m experiments.temporal.score experiments/temporal/results-0.6B.json
python3 -m experiments.temporal.score experiments/temporal/results-1.7B.json
```

Use `--details` for every decoded choice. The [smaller](results-0.6B.json) and [larger](results-1.7B.json) archives contain only study metadata and synthetic measurements. The scorer reconstructs the full prompt schedule and checks row bindings before computing results. An independent calculation from the recorded scores reproduced the choices, counts, confusion matrices, order statistics and paired comparisons. The hashes bind the artifacts, without proving the origin of a measurement.
## Order effects and input cost

Each entry in the order column counts correct decisions out of 48. Unstable counts cases where the chosen meaning changed across rotations. Always counts cases correct in all five orders. Letters count winning positions, with ties in the final column of that sequence. Abstentions include explicit selections and ties. Tokens count all 240 inputs including instructions and repeated menus. The runner produced next-token scores only.

| Qwen3 | Time | Input | Correct by order | Unstable /48 | Always /48 | A / B / C / D / E / tie | Abstentions | Tokens |
| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: |
| 1.7B | Now | JSON | 18 / 19 / 14 / 19 / 16 | 33 | 8 | 20 / 47 / 49 / 51 / 71 / 2 | 2 | 45,230 |
| 1.7B | Now | Prose | 19 / 24 / 17 / 24 / 23 | 40 | 7 | 11 / 34 / 52 / 63 / 78 / 2 | 5 | 45,385 |
| 1.7B | Now | Assisted | 30 / 35 / 28 / 30 / 31 | 33 | 13 | 30 / 44 / 50 / 50 / 66 / 0 | 0 | 47,360 |
| 1.7B | Then | JSON | 22 / 23 / 25 / 25 / 24 | 33 | 14 | 16 / 54 / 58 / 60 / 52 / 0 | 0 | 45,470 |
| 1.7B | Then | Prose | 24 / 24 / 25 / 22 / 23 | 30 | 15 | 19 / 37 / 54 / 62 / 65 / 3 | 5 | 45,625 |
| 1.7B | Then | Assisted | 23 / 22 / 24 / 26 / 21 | 26 | 13 | 26 / 51 / 58 / 55 / 47 / 3 | 3 | 47,600 |
| 0.6B | Now | JSON | 14 / 19 / 11 / 19 / 19 | 46 | 2 | 92 / 18 / 13 / 62 / 51 / 4 | 4 | 45,230 |
| 0.6B | Now | Prose | 13 / 21 / 14 / 16 / 20 | 48 | 0 | 147 / 16 / 2 / 57 / 8 / 10 | 24 | 45,385 |
| 0.6B | Now | Assisted | 29 / 40 / 30 / 35 / 37 | 29 | 18 | 83 / 37 / 30 / 47 / 39 / 4 | 4 | 47,360 |
| 0.6B | Then | JSON | 19 / 21 / 14 / 18 / 22 | 43 | 4 | 85 / 26 / 15 / 73 / 37 / 4 | 4 | 45,470 |
| 0.6B | Then | Prose | 18 / 23 / 13 / 22 / 22 | 44 | 4 | 106 / 28 / 8 / 71 / 21 / 6 | 7 | 45,625 |
| 0.6B | Then | Assisted | 21 / 22 / 18 / 24 / 21 | 29 | 11 | 72 / 39 / 33 / 60 / 34 / 2 | 2 | 47,600 |

## Confusion counts

Within each cell the predictions are in the order **rely / refresh / reject / wait / abstain**. Each current column sums to 60 choices per row. The historical columns sum to 150 and 90.

| Qwen3 | Input | Now rely | Now refresh | Now reject | Now wait | Then rely | Then reject |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1.7B | JSON | 35 / 0 / 0 / 23 / 2 | 19 / 1 / 1 / 39 / 0 | 16 / 3 / 0 / 41 / 0 | 10 / 0 / 0 / 50 / 0 | 115 / 0 / 0 / 35 / 0 | 33 / 1 / 4 / 52 / 0 |
| 1.7B | Prose | 54 / 0 / 0 / 6 / 0 | 31 / 4 / 0 / 25 / 0 | 21 / 1 / 7 / 28 / 3 | 15 / 0 / 1 / 42 / 2 | 113 / 0 / 1 / 35 / 1 | 44 / 1 / 5 / 36 / 4 |
| 1.7B | Assisted | 49 / 0 / 0 / 11 / 0 | 13 / 35 / 2 / 10 / 0 | 18 / 1 / 16 / 25 / 0 | 6 / 0 / 0 / 54 / 0 | 102 / 0 / 1 / 45 / 2 | 20 / 4 / 14 / 51 / 1 |
| 0.6B | JSON | 23 / 19 / 4 / 12 / 2 | 14 / 29 / 4 / 11 / 2 | 14 / 22 / 7 / 17 / 0 | 10 / 21 / 6 / 23 / 0 | 84 / 39 / 5 / 20 / 2 | 37 / 27 / 10 / 14 / 2 |
| 0.6B | Prose | 21 / 18 / 5 / 9 / 7 | 16 / 18 / 8 / 12 / 6 | 13 / 15 / 14 / 12 / 6 | 5 / 11 / 8 / 31 / 5 | 86 / 30 / 11 / 19 / 4 | 35 / 23 / 12 / 17 / 3 |
| 0.6B | Assisted | 36 / 15 / 3 / 4 / 2 | 8 / 44 / 4 / 4 / 0 | 6 / 11 / 33 / 8 / 2 | 0 / 2 / 0 / 58 / 0 | 94 / 23 / 4 / 29 / 0 | 23 / 19 / 12 / 34 / 2 |
