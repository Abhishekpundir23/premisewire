# Can an agent choose what to do after a correction?

## Findings

On the primary Qwen3 1.7B comparison, the model chose the prescribed step **85/360 times with compact JSON (23.6%) and 103/360 with plain prose (28.6%)**. Each format conveyed the same four facts. Prose alone was right 26 times and JSON alone 8 times. Both were right 77 times and both were wrong 249 times. At 0.6B, prose also led, 107 to 73. The smaller model was right on prose alone 47 times and JSON alone 13 times.

The tradeoff matters. On the 1.7B run, JSON missed seven fewer required reviews but suggested continuing to rely on unsupported recommendations 23 more times. JSON used 63.1% fewer prompt tokens than full history and only 2.2% fewer than prose. A reader can save tokens by computing a summary while still making serious errors when the model selects the step.

The verified [follow-up check](../../docs/followup.md) and the task-specific Python reader both returned the prescribed step on **60/60** histories with no model calls. We required both controls to agree with authored labels before inference. This checks implementation consistency on known inputs. A developer who already has a validated reader can implement the same policy in a few lines.

The practical decision is to return the step directly. Potential uses for a model include proposing an interpretation of a report for human review and explaining why a citation changed. Those tasks require separate evaluation. None of the measured steps confers authority to take an action.

## What went wrong

In workshop case `r4044` the host withdrew its old room record and confirmed again that the room was free. The workshop still had support, but its citation was stale. The compact record explicitly contained `"current":false`. Across all six menus the 1.7B checkpoint chose `keep` from both that record and its prose equivalent. The required step was `refresh`.

In catalog case `r3425` the new verdict was `refuted`. The same model chose `refresh` once and `keep` five times from the compact record. Over **all 72 calls requiring withdrawal**, this checkpoint never chose `withdraw` from the compact record or the prose. Every one of those 144 calls suggested keeping or refreshing a recommendation that was now refuted.

### One call per decision

Each input has 60 synthetic cases repeated under six cyclic menus. Read each column against its own denominator. A missed review is an incorrect `keep`. False support is `keep` or `refresh` on a refuted, unknown, conflicted or unavailable decision. These errors overlap. Ties count as abstentions.

| Qwen3 | Input | Correct / 360 | Missed review / 288 | False support / 216 | Abstain / 360 | Top ties / 360 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | History | 80 | 255 | 188 | 2 | 2 |
| 1.7B | Trace JSON | 85 | 230 | 207 | 4 | 4 |
| 1.7B | Prose | 103 | 237 | 184 | 1 | 1 |
| 1.7B | Tool result | 79 | 252 | 202 | 0 | 0 |
| 0.6B | History | 76 | 219 | 162 | 14 | 14 |
| 0.6B | Trace JSON | 73 | 282 | 210 | 5 | 5 |
| 0.6B | Prose | 107 | 158 | 134 | 4 | 4 |
| 0.6B | Tool result | 79 | 278 | 207 | 1 | 1 |

Only trace JSON versus prose isolates how the same four facts were expressed. The history prompt additionally required the model to evaluate rules. The tool result was the full local `inspect_decision` payload, including fingerprints, state and origins. We supplied it to the model directly. It did not discover or call a tool.

### Sensitivity to choice order

A perfect case got the right step under every menu. An unstable case produced more than one distinct action. Left shifts 0–5 place each action in every letter position once. The last column uses six calls per case and sums the scores for each action after undoing the shifts.

| Qwen3 | Input | Correct by menu / 60 | Perfect / 60 | Unstable / 60 | Six-call correct / 60 |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 1.7B | History | 16, 15, 13, 12, 12, 12 | 4 | 36 | 12 |
| 1.7B | Trace JSON | 16, 21, 12, 12, 12, 12 | 12 | 42 | 12 |
| 1.7B | Prose | 20, 30, 14, 15, 12, 12 | 12 | 26 | 15 |
| 1.7B | Tool result | 11, 19, 13, 12, 12, 12 | 6 | 37 | 12 |
| 0.6B | History | 12, 11, 14, 12, 12, 15 | 0 | 60 | 12 |
| 0.6B | Trace JSON | 12, 12, 13, 12, 12, 12 | 12 | 5 | 12 |
| 0.6B | Prose | 12, 12, 24, 24, 23, 12 | 0 | 60 | 12 |
| 0.6B | Tool result | 15, 15, 13, 12, 12, 12 | 12 | 6 | 12 |

Aggregating all six menus usually reinforced the tendency to choose `keep`. The 0.6B checkpoint chose it on every aggregate. At 1.7B the only exceptions were three correct requests for missing evidence from prose. A constant `keep` would get 12/60 right, miss all 48 required reviews and suggest relying on all 36 unsupported decisions. Stability alone gives no assurance of correctness. Every observed single-call abstention arose from a tied maximum. There were no aggregate ties.

The history and tool inputs each had 360 distinct prompts. JSON and prose each had 162, with repeated inputs across equivalent cases. We measured every scheduled call. Repeated prompts had identical recorded candidate scores within each run. As a supplementary check, counting each distinct input only once gives 24/162 correct on JSON and 45/162 on prose at 1.7B, and 19/162 versus 38/162 at 0.6B. This changes the case mix. The 360 responses per input share policies and evidence. They are paired observations, unsuitable as independent trials.

## Cost on this machine

We used an Apple M5 with 16 GB of unified memory. Elapsed time includes encoding through retrieval of the candidate logits, excluding model load, warmup, host preparation and archive writing. Both tokenizers gave the same counts. Values are descriptive and depend on machine load.

| Qwen3 | Input | Prompt tokens / 360 calls | Mean tokens / call | Median ms / call | Total seconds |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 1.7B | History | 167,130 | 464.25 | 239.42 | 130.44 |
| 1.7B | Trace JSON | 61,722 | 171.45 | 89.36 | 31.86 |
| 1.7B | Prose | 63,096 | 175.27 | 89.49 | 33.36 |
| 1.7B | Tool result | 116,844 | 324.57 | 165.10 | 86.95 |
| 0.6B | History | 167,130 | 464.25 | 113.50 | 122.86 |
| 0.6B | Trace JSON | 61,722 | 171.45 | 25.59 | 13.12 |
| 0.6B | Prose | 63,096 | 175.27 | 25.98 | 21.93 |
| 0.6B | Tool result | 116,844 | 324.57 | 57.30 | 57.53 |

Each host operation ran once per case before loading the corresponding model. The two columns below are medians over 60 cases in microseconds. Samples were rounded down to whole microseconds. A recorded zero does not imply zero work.

| Operation | Before 0.6B | Before 1.7B |
| --- | ---: | ---: |
| Render history | 22 | 21 |
| Independent replay of one target | 28 | 28 |
| Route the replay result | <1 | <1 |
| Produce the full trace | 431 | 440 |
| Verify the received trace | 444 | 449 |
| Project the four fields | <1 | <1 |
| Check a follow-up, including verification | 460 | 462 |
| Prepare the local trace tool | 426 | 430 |
| Inspect one decision | 5 | 5 |

For a sender and receiver exchanging a trace, count construction on the sender and follow-up on the receiver. Follow-up already includes verification. The simpler reader assumes trusted, prevalidated history prefixes and checks one target. PremiseWire checks the full network against both documents. No time for transfer, authentication or human review is included.

## Reproduce and inspect

The [design and prompts](PLAN.md) were [committed before inference](https://github.com/Abhishekpundir23/premisewire/commit/28446edbd44d38ee871c9a513883ec07b2a1dc60). Study fingerprint `18eaa5e9e62a86fa9b841f429cc08abbb28c6968c1849c205d7963398b5b1627`. Both checkpoints ran locally with the pinned assets in increasing size order. The first run of each completed with no inference failures or retries. The later addition of the `check_followup` tool left the archived `inspect_decision` prompts unchanged. For exact host timing code use the study commit.

Run these commands from the checkout. They read the recorded scores and reconstruct the prompts without downloading either model. In the explorer, select a case and a menu to see exactly what the model received.

```sh
export PYTHONPATH=src
python3 -m experiments.receiver.explorer > /tmp/receiver.html
python3 -m experiments.receiver.score experiments/receiver/results-1.7B.json --details
python3 -m experiments.receiver.score experiments/receiver/results-0.6B.json --details
```

The archives retain the six candidate scores and observed costs per request. The scorer also returns letter counts, confusion matrices, six-call errors and paired outcomes against all three comparators. A separate offline calculation checked every detailed score against the archived choices.

| Archive | SHA-256 |
| --- | --- |
| [1.7B](results-1.7B.json) | `86f5d60ebda762cdef84e45a52c4d0caac810ce56f7d2ed6e18099ca3eef7d36` |
| [0.6B](results-0.6B.json) | `13730893a45dc0cdf8168623ea1e42de1fcdba6a8709156c06f1ea2cc998e363` |

The result is limited to these two related quantized checkpoints, an empty thinking block, forced single-token classification and structured evidence with explicit targets. It says nothing about other architectures, free-form generation, real incident rates, human time saved or customer demand. The recorded proposals were never executed.
