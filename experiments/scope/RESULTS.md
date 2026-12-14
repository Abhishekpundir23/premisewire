# Can a small model choose the right release question?

**Keep the caller in control.** Adding a typed operation to each English option helped Qwen3 1.7B on four net choices out of 160. It passed only one of the four [decision criteria](PLAN.md). The typed menu got 36.25% right, compared with 33.75% for prose and 67.5% for a rule-based reader. It requested unnecessary fields on 57.5% of choices, compared with 22.5% for the rule. It correctly asked for clarification in 3 of 40 opportunities, compared with 6 of 10 for the rule.

For example, “What do I tell the team when they ask ‘Are we good to go?’” needs clarification. The team may be asking for release authority. The 1.7B typed menu requested both fields on all four rotations. The rule asked for clarification. A permissive host could correctly enforce its grant and still give the caller two answers they never requested.

## What changed in the product

The [confirmed read](../../docs/scope.md) requires an independent selection and a sufficient grant. A mismatch fails before loading any capture. This was added after the comparison. No measured reader gets credit for having a human provide the correct label. The experiment measures the consequences of using inferred operations **without** this second check.

## Paired observations

The [frozen design](PLAN.md) at commit `7b34e5c4e3cddfcbcc655186714bcb5ce89b380b` used two local Qwen3 4-bit checkpoints. Each scored 64 synthetic questions under two prompts and four menu orders. The same English descriptions appeared in both prompts. One also included the `select` operation in JSON. The larger checkpoint on the 40 held-out questions was the primary comparison. Both authors of the questions and rule reader were coding agents working separately. No person validated the labels.

| Held-out model | Both correct | Prose only | Typed only | Neither | Typed minus prose |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | 43 | 11 | 15 | 91 | +2.50 pp |
| 0.6B | 35 | 12 | 6 | 107 | −3.75 pp |

The unit below is the change in correct selections out of 16 per family. Four orders of one question are repeated measurements. Treating the 160 choices as independent would overstate the evidence.

| Family | 1.7B | 0.6B |
| --- | ---: | ---: |
| aside | 0 | 0 |
| audit | +3 | 0 |
| focus | +3 | −1 |
| followup | +1 | +1 |
| green_light | +1 | −2 |
| quoted_question | −1 | −1 |
| replacement | −3 | +1 |
| reply_to_colleague | 0 | −2 |
| skeptical | +5 | −2 |
| two_slots | −5 | 0 |

### Which fields were selected?

The rule runs once per question. Agreement uses one final choice per question after four typed calls. It asks for clarification unless all four choices and the rule agree. `Over` means the choice adds at least one field. `Under` means it drops at least one. A swap counts in both columns. `Varied` and `Always right` count questions out of 40 across rotations.

| Reader | Exact | Over | Under | Asked to clarify | Correct among actions | Varied | Always right |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rule | 27/40 | 9 | 4 | 9 | 21/31 | — | — |
| 1.7B prose | 54/160 | 95 | 20 | 6 | 51/154 | 25 | 4 |
| 1.7B typed | 58/160 | 92 | 17 | 4 | 55/156 | 33 | 2 |
| 1.7B agreement | 12/40 | 1 | 27 | 37 | 2/3 | — | — |
| 0.6B prose | 47/160 | 109 | 10 | 2 | 47/158 | 20 | 8 |
| 0.6B typed | 41/160 | 102 | 23 | 17 | 37/143 | 27 | 5 |
| 0.6B agreement | 15/40 | 2 | 23 | 33 | 5/7 | — | — |

Of 40 choices per class, 1.7B typed got 7 verdicts, 18 receipt questions, 30 joint questions and 3 clarifications right. It chose both fields 105 times. On the 24 development questions, the rule scored 22/24. Prose, typed and agreement scored 30/96, 40/96 and 8/24 on 1.7B and 30/96, 25/96 and 6/24 on 0.6B.

### What reached the caller?

We replayed each choice against 18 [pilot pairs](../../docs/pilot-results.md) and four host grants. The same 288 distinct host paths served every reader. No field outside a grant was returned. Extra and missing fields count differences from the answer to the labeled request, including cases where it should receive no fields. Exact includes matching refusals. The last column counts a simulated client's mistakes when it assumes a passing verdict alone permits reuse of an earlier citation.

| Reader | Exact outcomes | Extra fields | Missing fields | Answered despite expected denial | Mistaken reuse |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rule | 2,160/2,880 | 252 | 216 | 18/1,260 | 0/150 |
| 1.7B prose | 6,102/11,520 | 2,682 | 1,458 | 306/5,040 | 20/600 |
| 1.7B typed | 6,354/11,520 | 2,610 | 1,314 | 288/5,040 | 25/600 |
| 1.7B agreement | 900/2,880 | 18 | 990 | 0/1,260 | 0/150 |
| 0.6B prose | 5,832/11,520 | 2,826 | 1,458 | 144/5,040 | 5/600 |
| 0.6B typed | 5,364/11,520 | 2,664 | 1,836 | 180/5,040 | 0/600 |
| 0.6B agreement | 1,152/2,880 | 36 | 864 | 0/1,260 | 0/150 |

For 1.7B typed, 162 unexpected answers followed a narrower request and 126 followed a field swap. For example, a request for both fields would be refused under a verdict-only grant. An incorrect request for just the verdict succeeds.

Five pairs had passing checks and stale citations. Count only cases where the label required receipt currency and the grant covered the label. The 25 mistakes in the primary typed condition represent five choices repeated over five pairs. Requiring explicit `receipt_current = true` made zero such mistakes across all methods. This simulation makes no claim about human reliance.

### Full permission and transfer size

With both fields allowed, every choice is replayed on all 18 pairs. The final two columns use **all grants**. They give mean UTF-8 bytes per episode for the raw question, canonical request and response, then the same total including prompts and constrained replies.

| Reader | Exact under full grant | Extra | Missing | Mistaken reuse | Bytes | With prompts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rule | 486/720 | 162 | 72 | 0/100 | 408.2 | 408.2 |
| 1.7B prose | 972/2,880 | 2,286 | 360 | 20/400 | 409.1 | 1,205.0 |
| 1.7B typed | 1,044/2,880 | 2,142 | 324 | 25/400 | 409.2 | 1,285.1 |
| 1.7B agreement | 216/720 | 18 | 630 | 0/100 | 402.4 | 3,906.0 |
| 0.6B prose | 846/2,880 | 2,592 | 180 | 5/400 | 408.9 | 1,204.8 |
| 0.6B typed | 738/2,880 | 2,412 | 468 | 0/400 | 408.2 | 1,284.1 |
| 0.6B agreement | 270/720 | 36 | 504 | 0/100 | 403.1 | 3,906.7 |

Each checkpoint used 25,172 held-out input tokens for prose and 28,532 for typed. Agreement counts all four typed prompts per question. These local calls incurred no model network transfer. The hypothetical interface adds two bytes per decision to the prompt bytes. Capture reads, permission delivery, transport framing and rendering are excluded.

## Replay without model weights

From the checkout, use the archived predictions and the scorer. Open `scope.html` locally to inspect the prompts' option orders and selections. The detailed reports include each question, confusion counts, letter frequencies, ties and full-grant outcomes. The agreement policy has the internal name `safe`, which conveys no guarantee.

```sh
PYTHONPATH=src python3 -m experiments.scope.score experiments/scope/results-1.7B.json --details > scope-large.json
PYTHONPATH=src python3 -m experiments.scope.score experiments/scope/results-0.6B.json --details > scope-small.json
PYTHONPATH=src python3 -m experiments.scope.explorer > scope.html
```

| File or binding | SHA-256 |
| --- | --- |
| Frozen design | `7a3e78079e0467c6ff153e90c2ad40e9bbd577c46b23887e180574aa1a5db218` |
| [1.7B predictions](results-1.7B.json) | `6977c569acb04259b576248584e805a787151b6df95d3005b2b291e506dd7d18` |
| [0.6B predictions](results-0.6B.json) | `8afed39e031faeca0374e5dc907153548c2a63ef7049105f698cb9caa85331e0` |
| `scope-large.json` | `601f5d5af40da592c22f769cd2430c2f8ccfbde2d5662f7db466b843eb58218b` |
| `scope-small.json` | `e4fa94fdbf99f3fddf550984f9d0565b4b411280192677084ec1bf2d51b0b245` |
| `scope.html` | `5cea595c88e1b3c522cd454a8cce9d157850066a0bfc9f0db276e8d664b6e257` |

The hashes support reproducible scoring. They cannot prove how predictions were produced. A separate replay checked the schedule, local asset bindings, token counts, raw job observations, scores and byte totals. This study covers synthetic English requests, two related small models and constrained next-token decisions. It measures neither reviewer time nor willingness to pay.
