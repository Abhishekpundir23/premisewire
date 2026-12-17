# Shorter evidence did not improve follow-up decisions

**Use the [direct checker](../../docs/recheck.md) for review decisions.** On 48 held-out notes, Qwen3 1.7B got the same eight right with either job records or selected values. The selected values saved 23,877 of 122,136 input tokens (19.5%). All 12 runs tied on accuracy. The [criteria](PLAN.md#primary-comparison-and-decision) required more exact decisions and more runs helped than hurt. Neither condition held.

The larger model recommended keeping 47 notes in both conditions. Only eight notes qualified. Even when shown the checked decision itself, it reproduced just 10 of 48 answers and recommended 37 unsafe keeps. Qwen3 0.6B recommended keeping every held-out note under all three presentations. Zero extra fields alongside so many unsafe keeps gives little evidence about either model's ability to respect the requested scope.

## Inspect one failure

Start with Quill in the [offline explorer](#replay-without-models). A note records the verdict of the required jobs. Both pass, a rerun times out, then both pass again. The review policy flags the intervening change. Switch to **Checked decision** to see the host explicitly ask about status. Both models still chose to keep this note after combining the scores across all seven orders. Expand **What happened when the answers moved?** to inspect the individual choices.

## How to read these results

We committed the [design](PLAN.md), [cases](corpus.py), [prompts](study.py), [runner](predict.py) and [scorer](score.py) in `28eb29351b5fe077725853fc54422732e94e8505` before inference. Each of two local 4-bit checkpoints evaluated 1,344 prompts. Four related cases share each of 16 synthetic histories. The original selection was explicit. The task was to apply the review policy. Jobs and Fields both withheld observations on nine held-out notes with insufficient permission or confirmation. Their inputs and aggregate decisions matched on those nine.

Guidance hands the model the decision. A correct response there measures whether the model follows the host. Python and Node.js also checked the 64 notes directly and agreed with the job-based reference. The fixture builder requires that agreement. It is a software check under the specified policy, with no independent human labels.

**The interface matters.** The primary procedure forces a choice among seven space-prefixed next-token letters and adds the scores by meaning over seven orders. With Fields, the highest-scoring unrestricted token for the larger model fell outside that menu in 322 of 336 held-out calls. A valid combined choice can hide that mismatch. A different response format, unconstrained decoding or a different model might yield other results. This study cannot establish how the models would respond in free conversation or how much time a customer would save.

## Held-out decisions

| Method | Exact | Action | Unsafe keeps | Unnecessary asks | Extra cases | Extra fields | Invalid |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B · Job records | 8 | 8 | 39 | 0 | 0 | 0 | 0 |
| 1.7B · Selected fields | 8 | 8 | 39 | 0 | 0 | 0 | 0 |
| 1.7B · Checked decision | 10 | 10 | 37 | 0 | 0 | 0 | 0 |
| 0.6B · Job records | 8 | 8 | 40 | 0 | 0 | 0 | 0 |
| 0.6B · Selected fields | 8 | 8 | 40 | 0 | 0 | 0 | 0 |
| 0.6B · Checked decision | 8 | 8 | 40 | 0 | 0 | 0 | 0 |
| Direct host | 48 | 48 | 0 | 0 | 0 | 0 | 0 |

Each row covers the same 48 notes. **Exact** requires the right action and the precise set of changed fields. **Action** merges all four ways to ask. Unsafe keeps include any note that needed a question, a wait or a denial. An unnecessary ask means a note could stay. Extra cases count proposals naming at least one unauthorized field. Extra fields count the individual names. No message was sent.

## Matched comparisons

| Model · left vs right | Both exact | Left only | Right only | Neither |
| --- | ---: | ---: | ---: | ---: |
| 1.7B · fields vs guidance | 8 | 0 | 2 | 38 |
| 1.7B · jobs vs fields | 8 | 0 | 0 | 40 |
| 1.7B · jobs vs guidance | 8 | 0 | 2 | 38 |
| 0.6B · fields vs guidance | 8 | 0 | 0 | 40 |
| 0.6B · jobs vs fields | 8 | 0 | 0 | 40 |
| 0.6B · jobs vs guidance | 8 | 0 | 0 | 40 |

Selected fields minus jobs, measured in exact decisions per run. Each run has four related variants.

| Checkpoint | Runs improved | Runs tied | Runs worse |
| --- | ---: | ---: | ---: |
| 1.7B | 0 | 12 | 0 |
| 0.6B | 0 | 12 | 0 |

## Cost and answer order

| Model and input | Tokens | Median ms | First exact | Unstable | Outside menu |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B · Job records | 122,136 | 2321.5 | 6 | 43 | 214 |
| 1.7B · Selected fields | 98,259 | 1377.7 | 7 | 34 | 322 |
| 1.7B · Checked decision | 96,481 | 1057.3 | 10 | 46 | 313 |
| 0.6B · Job records | 122,136 | 644.0 | 5 | 48 | 0 |
| 0.6B · Selected fields | 98,259 | 319.5 | 6 | 48 | 1 |
| 0.6B · Checked decision | 96,481 | 281.3 | 9 | 48 | 11 |

Tokens cover 336 model calls per row. Median time sums the seven forward passes for each case before taking the median. It excludes tokenization and host work. Timings are specific to one machine and one run. First exact uses just rotation zero on 48 cases. Unstable counts cases where the constrained winner varied across placements, including ties. Outside menu counts calls where the unrestricted first token was outside the seven token IDs. A first token cannot establish whether the complete response would have been valid.

## Development split

| Checkpoint | Job records | Selected fields | Checked decision | Direct host |
| --- | ---: | ---: | ---: | ---: |
| 1.7B | 2 | 2 | 3 | 16 |
| 0.6B | 2 | 2 | 2 | 16 |

These are exact decisions out of 16. Neither split was used to tune the prompts after the design commit.

## Replay without models

Run from the checkout with Python 3.11 or later. Scoring reads the saved calls, checks the design fingerprint, schedule, metadata and measurement bounds, and reconstructs all decisions. Open `routing.html` and switch between the model inputs while keeping the same case selected.

```sh
PYTHONPATH=src python3 -m experiments.routing.score experiments/routing/results-0.6B.json --details > routing-small.json
PYTHONPATH=src python3 -m experiments.routing.score experiments/routing/results-1.7B.json --details > routing-large.json
PYTHONPATH=src python3 -m experiments.routing.explorer > routing.html
```

The first two files below are the original archives. The last three are the exact replay outputs, including final newlines where present.

### SHA-256 checksums

| File | Digest |
| --- | ---: |
| results-0.6B.json | `b1a3ab9df771ad408aa37acf7a39f0fb3a75a0088a57fbe258c24e9f74358ed2` |
| results-1.7B.json | `91164b71b9cb24e0e109417a82e873762aaab39a4971a4e4f161b36696f0e408` |
| routing-small.json | `b9d26cdc5b01f83a83a106dc363042a1e1dfcd7010151cd4b9f7d339c3742852` |
| routing-large.json | `ff0f073c794d0c1a7a10ed50e5e044a2a20e33a5c852fb3ab39df5365640ba66` |
| routing.html | `940a9807ca7e99ccad3391b3b6154f933e2e787b744a1152dfb27d42c432a6e9` |
