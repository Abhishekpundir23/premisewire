# Can Show all keep the first two claims in place?

27 December 2026. Freeze this plan, the new synthetic conversations, evaluation code and reader implementations locally before scoring. Publish results including failures. No inference, production data, measured human behavior or edits to a live journal.

## Paired comparison

Use 32 new English requests. Eight histories each have 3, 5, 8 or 12 active assertions by the writer, plus a withdrawal and another writer. Each size has six requests with an intended ID and two that need clarification. The readers never receive the labels. Reuse the [existing ranking and wording](../correction_choices/PLAN.md). Keep **None of these** available at each step. Never assume the first suggestion is correct.

Compare four paths on the same inputs.

1. **Full first** sends the chronological menu and a final reply.
2. **Replace** sends the ranked short menu. On **Show all**, send that action, the chronological menu and its final reply.
3. **Local replace** does the same with a previously agreed local reconstruction of the chronological menu. Charge zero bytes to send that menu. The old full-view reply alone does not bind the opening.
4. **Append** uses the same short menu and action. Both hosts independently retain the first two IDs and append the remaining ones in chronological order. Send only the final reply bound to that local display after expansion.

On any short path answer immediately if the intended ID is visible, otherwise expand, including on all ambiguous requests. Then choose the intended ID or explicit None. Also score a stress case where every writer asks to expand. The unit is one conversation. Summarize the main simulation overall and by size. Report the stress case separately.

## Measures and decision

Count an extra question for each expansion. For each of the two original claims count a repeated label if reinserted, a move if its row index changes, and distance as the absolute change in index. Count whitespace-separated words in `ID literal evidence`. Count **Show all** and **None of these** whenever offered. Charge retained claims once in the append path. Also report the word cost of looking at all rows again, identical to replacement. These accounting rules cannot measure time, attention, scroll position or mistakes by real users.

Count actual canonical UTF-8 bytes of menus and replies, including any short-path answers that finish immediately. Show the size of the saved local expansion separately. Exclude the shared request, journal synchronization, trusted action channel, rendering, transport framing and test harness. Every path assumes two hosts already have the same current local journal.

Advance append for more testing if it preserves every eligible ID exactly once, moves and reinserts zero original claims, adds no questions over replacement and cuts aggregate bytes by at least **10%** against explicit replacement in the main simulation. Require exact agreement and zero incorrect acceptances below. Report both alternative baselines even if they cost less. This is an engineering decision for this sample.

## Cross-reader checks

On all 32 histories independently rebuild the short menu, Show all reply and expanded display in Python and Node.js. Compare bytes, then use each reader's own display. Exchange and verify every legal final reply in both directions. The harness compares local displays for testing only.

Reject a foreign, withdrawn or missing ID and another Show all action as a final choice. Reject swapped opening rows even on None. For every legal reply try replacing its trusted selection, using the Show all action as the final reply and using the final reply as Show all. Reject opening, answering and verifying against each of three changed inputs. Revoke the grant, renew its generation or withdraw the oldest eligible assertion and append its opposite with a fresh grant for that journal. Count old ID replies that would still name an active claim. Stop on any discrepancy. No check can prove that a user intended the ID, or prevent replay of an identical current conversation without host state.
