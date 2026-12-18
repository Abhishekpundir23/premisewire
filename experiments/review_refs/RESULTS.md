# What crosses a review handoff?

**Use a fixed template when the layout is known.** If a drafting worker needs to assemble fields without receiving the answers, let the receiver [resolve references](../../docs/review-refs.md) against its own selection. This adds an origin check. It does not improve accuracy over freshly comparing literal values on these examples.

## Nineteen scripted reports

Mira saw a failed rerun that Jo missed. The same build later passed. Each method receives the same requested slots and an independently determined answer from job records and known display positions. Five scenarios block delivery entirely. Fourteen have a current answer available. The draft can still be wrong.

| Method | Valid inputs | Correct reports | Wrong reports | Valid withheld | Invalid withheld | Draft bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Unchecked copy | 6 | 6 | 13 | 0 | 0 | 2,911 |
| Freshly checked copy | 6 | 6 | 0 | 0 | 13 | 2,911 |
| References | 5 | 5 | 0 | 0 | 14 | 1,685 |
| Direct template | 14 | 14 | 0 | 0 | 5 | 0 |

Five drafts were ready to use, including an explicitly approved reversal of field order and two fields on one note. Seven altered the requested selection, a value or a token. One forwarded another reviewer's answer. Five became unavailable after a permission change, a neighboring confirmation, a new publication, packet damage or loss of the feed. The unchecked copy released all five unavailable reports and eight incorrect drafts.

The remaining case moved the draft to an otherwise identical new desk. Its literal answers still matched. Freshly checked copies therefore passed six reports. References depend on the exact queue and rejected the replacement. Each method's valid and invalid counts reflect its own contract. A template ignores the draft and answers whenever the requested cells remain available. It has no ability to validate a draft.

## Costs and scope

The ready two-cell report used 172 bytes for full typed records, 99 for references and 19 for the two scalar answers. Across all drafts, bare scalar arrays would need just 328 bytes but omit IDs, fields, event revisions, the live-verdict boundary and the original queue binding. Counts cover only outbound canonical JSON bytes without a final LF. Issuing references, distributing trusted evidence and returning resolved cells are additional work. A draft may be linked across repeated appearances of the same references in the same queue.

These scenarios deliberately concentrate failures. They estimate no real-world rate or customer savings. [Replaying the four policies inside LangGraph](../../integrations/langgraph/README.md) checks what ends up in a paused workflow. [The model study](../ref_copy/RESULTS.md) asks whether actual model responses can carry a usable reference.

## Replay

```sh
PYTHONPATH=src python3 -m experiments.review_refs --details > reports.json
PYTHONPATH=src python3 -m examples.review_refs_demo > refs.html
```

Open `refs.html`, select **Swap fields** and compare each method. Try **Same answers, new desk** to see the difference between matching values and matching the queue. The page uses display labels in place of the random tokens. The byte counts come from the actual wire. The detailed report including the final LF has SHA-256 `159498e3bd060c429d1c7cad66864eedf40cc58e8ff209c59f015015a3b6ac5e`.
