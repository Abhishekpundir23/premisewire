# Separate field judgments reduced unnecessary requests and lost useful answers

**Keep explicit caller selection.** On the 48 held-out requests, Qwen3 1.7B asked for an unnecessary field 14 times with separate judgments and 26 times with the menu. It also produced just 10 correct actions compared with 22. The existing English rule produced 25 correct actions and 13 overbroad proposals. The three-question method passed two of six [registered criteria](PLAN.md).

Try this in the [offline exercise](#replay-the-trial). “I already know the old receipt is stale. What’s the result of the new checks?” The menu requested both fields. Separate judgments and the rule correctly selected just the verdict. Now consider “Tell me if the rerun passed. Sorry, I meant to ask if my earlier proof is still current.” The menu got the correction right. The other two readers agreed on a wrong request for both fields.

## Primary comparison

We froze [the design](PLAN.md) in `a14e59aa4158258657621b9ee8a37ef15c49a6c6` before running either checkpoint. Each model made 640 calls covering 64 synthetic English messages. We paired two ways of obtaining **one selection per message**. Menu sums the scores for each meaning over all four letter positions. Fields asks about verdict, receipt and ambiguity separately, using both answer orders for each. Inference ran offline. We used the previous English rule unchanged.

| Held-out checkpoint | Both correct | Menu only | Fields only | Neither | Fields minus menu |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3 1.7B, primary | 7 | 15 | 12 | 14 | −3/48 |
| Qwen3 0.6B, secondary | 7 | 5 | 11 | 25 | +6/48 |

Each family has four questions. The change in correct answers by family shows why the average alone is a poor guide to handling corrections.

| Family | 1.7B | 0.6B |
| --- | ---: | ---: |
| Changed mind | −2 | +1 |
| Choice of answers | −2 | 0 |
| Discarded quote | −1 | 0 |
| Embedded request | +1 | 0 |
| Explicit exclusion | 0 | 0 |
| Informal wording | +1 | +1 |
| Known answer | +3 | 0 |
| Negative polarity | 0 | +1 |
| Relayed question | 0 | +1 |
| Split responsibility | −1 | +1 |
| Thread reply | −2 | +1 |
| Time reference | 0 | 0 |

### Actions and clarifications

Exact includes correct clarifications. Correct actions require the right fields. Each set has 36 actionable requests and 12 that need clarification. A swap counts as both over and under. An overbroad request can contain two extra fields.

| Reader | Exact / 48 | Actions / 48 | Correct actions | Clarifications | Unnecessary clarifications | Acted on ambiguity |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English rule | 33 | 39 | 25 | 9 | 1 | 4 |
| 1.7B menu | 22 | 48 | 22 | 0 | 0 | 12 |
| 1.7B fields | 19 | 24 | 10 | 24 | 15 | 3 |
| 0.6B menu | 12 | 48 | 12 | 0 | 0 | 12 |
| 0.6B fields | 18 | 13 | 8 | 35 | 25 | 2 |

| Reader | Over | Under | Extra fields requested | Required fields omitted | Calls | Input tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English rule | 13 | 2 | 16 | 2 | 0 | 0 |
| 1.7B menu | 26 | 0 | 36 | 0 | 192 | 34,240 |
| 1.7B fields | 14 | 19 | 15 | 26 | 288 | 35,616 |
| 0.6B menu | 36 | 0 | 48 | 0 | 192 | 34,240 |
| 0.6B fields | 4 | 26 | 5 | 30 | 288 | 35,616 |

On the 16 development questions, exact choices were 16 for the rule, 7 and 7 for the 1.7B menu and fields, and 4 and 5 for the 0.6B menu and fields. Development added 11,020 menu tokens and 11,282 fields tokens per model. The largest input total per request was 732 for menu and 770 for fields. Both fit the preselected 1,152-token cap.

### What failed the adoption criteria?

Fields lost to both baselines on exact selection and correct actions, exceeded the rule's overbroad count by one, and produced 15 unnecessary clarifications against a limit of one. It passed the shared-error and token checks, with six wrong actions in agreement with the rule versus eight for menu and 4.02% more input tokens. On the smaller model the menu always chose both after aggregation. Fields passed the additional restraint check there. Neither model passed all six.

**Exploratory observation after scoring.** In all 15 unnecessary clarifications on the primary model, the ambiguity judgment was yes. On 11 of those requests, the other two judgments identified exactly the right fields. For example, “Leave out the latest verdict. Does the proof from before the rerun still hold up?” correctly yielded no for status and yes for receipt. The third answer overrode them. On the 12 genuinely ambiguous or unsupported requests, that same judgment was yes only six times. A new study should separate missing context from unsupported requests and measure the cost of a targeted follow-up. The current comparison cannot validate that change.

### Sensitivity to order

Count questions with at least one different raw choice when options move. The last column covers all eight assignments of the already measured two-way choices. These diagnostics have different numbers of opportunities to change. They do not increase the primary sample size.

| Model | Menu, four rotations | Flip status | Flip receipt | Flip ambiguity | Reverse all three at once | Fields, eight assignments |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B | 42 | 13 | 17 | 29 | 32 | 34 |
| 0.6B | 36 | 36 | 44 | 40 | 13 | 45 |

## Consequences on a release review

Each of 48 proposals is replayed on 18 synthetic observations under four independent grants. A host either supplies all requested fields or withholds the answer. We compare each result with the host outcome for the labeled request. Across the 288 distinct paths no returned field exceeded the grant. The repeated outcomes describe a simulation, with no independent samples beyond the original requests and fixtures.

| Reader | Exact outcomes / 3,456 | Extra fields returned | Missing fields | Answered despite expected denial / 1,512 | Mistaken reuse / 180 |
| --- | ---: | ---: | ---: | ---: | ---: |
| English rule | 2,736 | 324 | 216 | 18 | 5 |
| 1.7B menu | 2,088 | 684 | 252 | 0 | 0 |
| 1.7B fields | 1,692 | 378 | 810 | 72 | 0 |
| 0.6B menu | 1,728 | 864 | 432 | 0 | 0 |
| 0.6B fields | 1,404 | 126 | 954 | 18 | 5 |

Mistaken reuse assumes a passing status means an old receipt can still be cited if the answer omits currency. It applies only when the labeled question needs currency, the grant covers it, and the checks pass with a stale citation. The client that insists on explicit positive currency made zero such mistakes.

### A second reader can share the error

We exercised all 1,152 host paths with confirmation. Every mismatch stopped before either capture was loaded. A matching choice still had to pass the permission check. Separately we simulated a fallible confirmer using the English rule on the question alone. We never passed the label as the confirmer's answer.

| Proposal | Mismatch | Both clarify | Correct action agreed | Wrong action agreed | Correct actions blocked | Wrong actions blocked | Extra fields returned after agreement |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B menu | 24 | 0 | 16 | 8 | 6 | 18 | 198 |
| 1.7B fields | 25 | 8 | 9 | 6 | 1 | 8 | 126 |
| 0.6B menu | 25 | 0 | 11 | 12 | 1 | 24 | 270 |
| 0.6B fields | 30 | 7 | 8 | 3 | 0 | 2 | 54 |

The first six counts are over 48 questions. The last column repeats those choices over all pairs and grants. A mismatch blocks the proposal even if one reader is correct. There is no automatic correction. In actual use, obtain the caller's independent selection and follow the [confirmation procedure](../../docs/intent.md).

## Replay the trial

From the checkout with Python 3.11 or newer, generate the detailed reports and standalone exercise. No model packages are needed for replay.

```sh
PYTHONPATH=src python3 -m experiments.intent.score experiments/intent/results-1.7B.json --details > intent-large.json
PYTHONPATH=src python3 -m experiments.intent.score experiments/intent/results-0.6B.json --details > intent-small.json
PYTHONPATH=src python3 -m experiments.intent.review > intent.html
```

Open `intent.html`. Every session shuffles the 48 held-out requests. Choose first to reveal how the two 1.7B methods and the rule interpreted the same request. Your answers remain in the tab and disappear on restart or reload. The page demonstrates a confirmation step. It does not authenticate anyone or send a request. The answers are embedded in the HTML, so this is a practice exercise.

| Binding or file | SHA-256 |
| --- | --- |
| Design | `0a5b3b5098a018d8f066d290c7e3e026aee4a81abc28bcfde18cececc858efd4` |
| [1.7B archive](results-1.7B.json) | `ae59daff8b9f998d1a1d75465e4a20e38f0b245946b30b52dcd72ecaa8561e41` |
| [0.6B archive](results-0.6B.json) | `f857016453aa6c9ccdc7b810edb601a3e5005920af65ebce2af789dd54280a0d` |
| `intent-large.json` | `f55b2bfc400936ddf1d5a9e1ab5f4a5a2c04c7ec5aebd86e323fc75e081d60fe` |
| `intent-small.json` | `e4886c8a12d0fdc339979dcf3a458638b641c8f7e0fbb21940b27b4012a8d3ef` |
| `intent.html` | `6496a3b288b1ed2aab23780a866c2851843888ec0404b07ee40ccb958a57ad05` |

A separate calculation matched the schedule, pinned assets, token counts and detailed reports from the recorded logits and raw fixtures. Digests cannot prove inference provenance. The English labels are synthetic, with no human validation. These two related small models used constrained choices. The methods differ in wording, number of calls and answer alphabet. This study cannot establish the behavior of other models, reviewer effort or market demand.
