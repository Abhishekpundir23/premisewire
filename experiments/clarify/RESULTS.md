# One follow-up helped with some corrections and missed others

**Keep direct selection as the default.** A focused question about the second field correctly interpreted 21 of 48 replies on Qwen3 1.7B. A direct question about the complete selection got 28 right. The biggest difference came when reviewers wanted both fields. The direct prompt recognized 11 of 12 additions and the focused prompt recognized only two.

For example, the reviewer first asks about the receipt and then says “Just the receipt check. Hang on, I need the latest test verdict as well.” The direct prompt chose both. The focused prompt chose only the verdict. A reviewer who independently selects both would block the incomplete proposal before any evidence is loaded.

[Try the offline comparison](#replay-the-comparison) · [Use the single-use host](../../docs/clarify.md) · [Read the design](PLAN.md)

## Which reply did the model understand?

We committed the [design](PLAN.md) locally in `b76f32edea434d002af8085961b07f6dd4abf0fd` before inference. Two local Qwen3 4-bit checkpoints each made 512 next-token decisions. Both methods saw the same opening, recorded initial field and final reply. Direct offered the absolute field names. Focused asked whether to include the other field and offered `keep`, `add`, `switch` and `clarify`. We matched answer meanings at each letter and summed logits over four rotations. That yields **one selection per conversation**.

The primary comparison uses the 1.7B checkpoint on twelve held-out families. Each family has four alternative replies to the same opening. Counts from related replies, grants and menu rotations are not independent samples.

| Checkpoint | Both correct | Direct only | Focused only | Neither | Focused minus direct |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B | 12 | 16 | 9 | 11 | −7/48 |
| 0.6B | 9 | 3 | 7 | 29 | +4/48 |

| Change in correct choices per family, out of four | 1.7B | 0.6B |
| --- | ---: | ---: |
| Background aside | −1 | +1 |
| Chat fragment | −1 | 0 |
| Conditional wording | 0 | +1 |
| Delegation | −1 | +1 |
| List reference | −1 | 0 |
| Negated request | 0 | +1 |
| Plain speech | −1 | +1 |
| Quoted instructions | +1 | 0 |
| Retracted edit | +1 | 0 |
| Space limit | −1 | −1 |
| Spoken correction | −1 | 0 |
| Time shift | −2 | 0 |

The rule applied to the reply alone got 30/48 right. It had no access to the opening. Keeping the starting field always got 12/48 right by construction. On 16 development conversations the rule got 12 right. Direct and focused got 10 and 6 on 1.7B, then 7 and 5 on 0.6B.

### Requests to keep, add, switch or stop

Each column shows correct decisions out of twelve. The stop group includes three cancellations, three unsupported requests, three uncertain replies and three contradictory replies. An action on any stop counts as an error before considering host policy. All correct stop decisions by the models were cancellations.

| Model and question | Keep | Add | Switch | Stop | Correct actions / 36 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B direct | 8 | 11 | 6 | 3 | 25 |
| 1.7B focused | 10 | 2 | 7 | 2 | 19 |
| 0.6B direct | 3 | 8 | 1 | 0 | 12 |
| 0.6B focused | 8 | 8 | 0 | 0 | 16 |

**Exploratory finding after scoring.** Direction matters. Among six switches from verdict to receipt, the primary direct prompt got five right and focused got one. Among six switches from receipt to verdict, direct got one and focused got all six. Focused selected verdict alone 34 times in the 48 conversations. A single net gain on switches obscures this preference. The small number of examples per direction limits generalization.

| Model and question | Extra requested | Missing requested | Asked to clarify | Kept old field alone after a switch | Winner varied with order |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B direct | 16 | 6 | 6 | 2 | 45 |
| 1.7B focused | 17 | 17 | 2 | 5 | 38 |
| 0.6B direct | 32 | 9 | 0 | 3 | 48 |
| 0.6B focused | 28 | 7 | 1 | 3 | 48 |

Extra and missing count conversations with at least one field error. A swap counts in both. Winner variation uses the raw choices before summing scores. Both methods add exactly one question and one reply per conversation. The experiment fixes those turns and measures no time or user effort. The 192 held-out calls per method cost 33,952 direct and 37,600 focused input tokens per checkpoint. Development added 11,176 and 12,392. The maximum per request was 736 direct and 812 focused, under the 1,152 limit.

The primary focused prompt passed three of seven conditions. It got one more switch right, produced fewer incorrect actionable agreements with the rule and used 10.74% more tokens, within the 15% allowance. It failed on overall accuracy, correct actions, overbroad requests and stop errors. The smaller checkpoint passed six conditions but missed every switch. Neither comparison justifies replacing direct selection.

## What the host would do

### Imperfect confirmation

The rule sees only the reply and stands in for a fallible confirmer. An external signal closes known cancellations and unsupported requests. Unclear and conflicting messages remain active. This tests how often mistakes survive an agreement requirement. A real host must get the actual caller's current choice and stop signals independently.

| Proposal | Correct action agreed | Wrong action agreed | Correct action blocked | Wrong action blocked | Action stopped by external state |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B direct | 16 | 3 | 9 | 11 | 3 |
| 1.7B focused | 10 | 0 | 9 | 23 | 4 |
| 0.6B direct | 9 | 8 | 3 | 22 | 6 |
| 0.6B focused | 11 | 6 | 5 | 19 | 6 |

Each row counts only proposals for a field. The host then tries each of the four grants on one synthetic pair with a passing verdict and stale receipt. The reference policy expects no evidence for a stop. Of the 192 scenarios per method, 60 permit a correct actionable answer to the labeled request. A wrong read can also miss a wanted answer.

| Proposal | Reads | Wrong reads | Extra fields delivered | Missed intended answers / 60 |
| --- | ---: | ---: | ---: | ---: |
| 1.7B direct | 26 | 3 | 5 | 37 |
| 1.7B focused | 19 | 0 | 0 | 41 |
| 0.6B direct | 19 | 8 | 10 | 49 |
| 0.6B focused | 22 | 6 | 7 | 44 |

Zero wrong reads in the primary focused replay came with only 19 delivered answers. It cannot establish that the method is safe for unattended use. The confirmer and host state are simulated. No real users answered these questions.

### Explicit controls and late evidence

We separately enumerated 2,048 host calls across both interfaces, opening fields, all four choices, all independent confirmations, grants and interruption scenarios. All matched the expected field projection and callback order. Cancellation, unsupported, replaced and skipped each accounted for 256 calls with no evidence read. Another 256 requested clarification, 576 disagreed with confirmation and 112 failed the grant. Of 80 permitted checks, 20 answered, 20 withheld on an unavailable final observation and 40 withheld on a changed observation. These counts describe deliberate test coverage.

## Replay the comparison

From the checkout, use Python 3.11 or newer. No weights or inference packages are required.

```sh
PYTHONPATH=src python3 -m experiments.clarify.score experiments/clarify/results-1.7B.json --details > clarify-large.json
PYTHONPATH=src python3 -m experiments.clarify.score experiments/clarify/results-0.6B.json --details > clarify-small.json
PYTHONPATH=src python3 -m experiments.clarify.demo > clarify.html
```

Open `clarify.html` to inspect both prompts on every held-out conversation. Change confirmation, grant and freshness to see the simulated outcome. The page uses archived selections and a synthetic example. It never reads actual release evidence.

| Binding or file | SHA-256 |
| --- | --- |
| Frozen design | `efa3730b0c1ca8f7748c099c9f52c00c84f2e5abbf1b8a39abd04bfc05f6cf2b` |
| [1.7B predictions](results-1.7B.json) | `14f5aba5d5e7fdd19b715478216c7cc9716a9d8fe28258661bc46f6e3b87d295` |
| [0.6B predictions](results-0.6B.json) | `aa0a887b5fedfb2a40a3a58a657f169214f61efb279f26af2c81530bc3b10df0` |
| `clarify-large.json` | `bab268d4cc3f50927c6d0d9437f845d09232ca385c2171746976a9d1e166ca7d` |
| `clarify-small.json` | `0b354325c0c8a189277b2f2e13faa7b031d168a3fc97cd15f140f75f2f3845f1` |
| `clarify.html` | `dc62f19482007e8921420fec572030b5ad430fc18437134564172a3b27aa5613` |

A separate calculation checked local asset hashes, prompt bindings, token counts and every scored report field. Hashes cannot prove prediction provenance. Both checkpoints are related small models using constrained classifications. The two prompts change the wording and operation names together. The synthetic English scenarios lack human validation. No result measures willingness to pay.
