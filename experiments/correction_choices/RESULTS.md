# Two suggestions or the complete list?

**The two suggestions included 29 of 36 intended claims. Expanding the list exposed the remaining seven.** In the [planned simulation](PLAN.md) the shorter first screen reduced displayed words by 20.4% across 48 conversations. That fell short of the 25% target. Keep the complete list available, leave the choice unanswered by default and check the displayed IDs again when a reply arrives.

[Try the map export conversation](../../docs/correction-choices.md) · [Synthetic conversations](cases.json) · [Ranking](../../src/premisewire/correction_choices.py) · [Replay](study.py)

## A miss in the first two

In `audio-routes` the tester wants to correct the result of **listening** to a memo through a wired headset. The first two suggestions cover recording a memo and using the microphone during calls. Both contain “wired headset”. The intended assertion says “Memo playback crackles over the wire.” It ranks below both. A writer who recognizes the mistake can select **Show all** and find `qa:7`.

## Simulated reading effort

Each history contains six active assertions by the requester, a withdrawn assertion and another writer's report. Nine requests per family identify one assertion and three need clarification. The intended assertion occupies each eligible chronological position six times. An independent coding agent saw the shuffled requests and eligible claims without answers and agreed with all 48 labels. No people were timed or tested.

The complete view opens in chronological order. The short view scores words shared by the request and each eligible assertion. Words shared with fewer candidates count more. Both views offer **None of these**. For comparison, the last two eligible assertions by recency alone include 12 of the 36 intended claims.

| Request family | Intended in short view / 9 | In newest two / 9 | Expansions / 12 | Full words | Short path words |
|---|---:|---:|---:|---:|---:|
| Similar names | 7 | 3 | 5 | 808 | 649 |
| Repeated events | 6 | 3 | 6 | 755 | 688 |
| Revisions | 9 | 2 | 3 | 771 | 505 |
| Indirect references | 7 | 4 | 5 | 768 | 628 |
| **Total** | **29 / 36** | **12 / 36** | **19 / 48** | **3,102** | **2,470** |

The complete view took 48 questions. The short path took 67, including 19 follow-ups. We assumed a writer who recognizes the intended claim when visible. Seven writers needed a second question to locate it. All twelve ambiguous cases expanded before selecting None. Each display charges for the IDs, literals, evidence and action labels. Expansion charges for the entire list again.

If all twelve ambiguous requests instead ended immediately with None, the total would fall to 1,706 words, a 45.0% reduction. That sensitivity check depends on knowing when to stop looking. As a separate observation after scoring, the two initially visible claims accounted for 387 words repeated on expansion. A future interface could keep them in place. We did not test whether this would reduce reading time.

**Blindly choosing the first row would still be wrong 29 times out of 48** on the short view and 42 times on the full view. Both readers accepted those exact displayed choices. Every guess on an ambiguous request counts as wrong. The check establishes which options the writer could review. It cannot establish the writer's intent.

## Replies after a correction

Python and Node.js independently reconstructed the two views and exchanged identical canonical bytes. The table gives counts for each reader. The negative checks cover deliberate changes to the original inputs.

| Check | Outcome per reader |
|---|---:|
| Menus verified | 96 / 96 |
| Legal replies verified, including expansion and None | 528 / 528 |
| Invalid selections rejected | 432 / 432 |
| Active but hidden IDs rejected, included above | 192 / 192 |
| Substituted original selections rejected | 528 / 528 |
| Attempts to answer stale menus rejected | 1,584 / 1,584 |
| Previously valid replies rejected after a change | 1,584 / 1,584 |

Each set of 1,584 includes 528 attempts after revocation, 528 after renewal and 528 after a correction. The harness withdrew the oldest eligible assertion and added a replacement with opposite polarity. Of the 384 original ID selections across both views, 324 still pointed to active assertions after this correction. Those IDs could pass an activity check alone. The menu check rejected all the old answers, including these 324. A fresh grant for the current journal is required to reopen.

The short path met the target for initial coverage, retained all 36 intended claims after expansion and passed the replay checks. It missed the reading target. The independent calculation of rankings, word counts and first-row errors reproduced the totals. The experiment used synthetic English, fixed-size lists and no language model. It gives no estimate of actual click behavior, user preference or savings in a customer workflow.

## Reproduce offline

Run from the checkout with Python 3.11+ and Node.js 22+. The first command produces the complete aggregate JSON. The second checks the frozen results, API and demo.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_choices
python3 -m unittest discover -s tests -p 'test_correction_choice*.py'
```

The local fingerprint was recorded before scoring. It covers the plan, inputs, study runner, Node.js peer and both languages' choice and target modules. The plan and results were committed together. The fingerprint identifies the files and does not independently timestamp them.

```text
41f4458300f6024b0531e39f8fd6ea21fe6f14f5338105e7d7506d700fd39c2e
```
