# Review a draft before agents rely on it

A scheduling assistant reports that a repair visit can proceed. The first report actually said the schedule was unavailable. The third withdrew an assignment for the wrong date. Correcting either mistake alone leaves a false approval. A reviewer needs the original text, a precise target for the correction and a way to see what the edits mean together.

## Try the repair visit

Launch `premisewire studio --open` and select **Review**. The example uses four reports from [case r7921](../experiments/transfer/RESULTS.md#reading-individual-reports). The local model read all four as yes in two different answer orders.

1. Set `scheduler:1` to **Unclear**. The proposed visit still has support from two other apparent assignments.
2. Set `scheduler:3` to **Withdraw**. Choose `report:scheduler:2`. Without a target the preview pauses. With the target selected it changes to **Unknown**.
3. Follow **Check target scheduler:2** and confirm **Yes**. The assignment existed and was withdrawn. Whether the depot has stock can no longer affect this decision.
4. **Save choices** downloads the selected readings and targets, bound to this exact proposal. **Reset choices** clears the local selection. **Load choices** replaces the current selection after checking the file against the draft. It rejects incompatible snapshots, changed reports and inconsistent withdrawal choices.

![Two edits change the repair visit from supported to unknown](review.png)

Try **Unresolved** when a source is unavailable. This defers a question and keeps the full range of interpretations open. **Unclear** is an answer that the report makes no claim. Neither operation changes the evidence log. Closing the tab discards unsaved choices.

## Run the same review from a terminal

With the package installed, run these commands at the repository root. The [example choices](../examples/visit-choices.json) are the same as those saved after step three.

```sh
premisewire example visit > visit.pw
premisewire example visit --proposal > visit.json
premisewire review visit.pw visit.json
premisewire review visit.pw visit.json --decisions examples/visit-choices.json
premisewire ask visit.pw visit.ready
```

The first review suggests inspecting `scheduler:3`. The second returns `proposed="supported"`, `preview="unknown"` and `possible=["unknown"]`. The final query still sees an empty history. A successful review command means the calculation ran. Invalid withdrawals, unresolved readings and unsettled decisions appear in the JSON. Malformed input and stale files exit with code 2.

To let an agent inspect the result, start [MCP with the draft and choices](mcp.md#inspect-a-proposed-review). The client can read a summary. It cannot submit choices, access the text or write evidence through that tool.

## Connect a source

Use **Edit inputs** to paste a document and its proposal. The host supplies the goal, original source text, writer IDs and subjects. The engine checks permissions, identities within the proposal and correction targets. The host authenticates the actual writers and the reviewer. A model or a person can suggest readings. Review does no text classification or network inference.

```python
from pathlib import Path
from premisewire import digest, parse, review
from premisewire.protocol import decode

policy, events = parse(Path("visit.pw").read_text(encoding="utf-8"))
draft = decode(Path("visit.json").read_bytes())
assert draft["digest"] == digest(policy, events)
result = review(policy, events, draft)
decisions = {
    "review_id": result["review_id"],
    "choices": {
        "scheduler:3": {"reading": "withdraw", "ref": "report:scheduler:2"},
        "scheduler:1": {"reading": "unclear", "ref": None},
    },
}
edited = review(policy, events, draft, decisions=decisions)
assert edited["requires_assertion"] == ["scheduler:2"]
assert edited["change"] == {"reports": ["scheduler:1", "scheduler:3"], "minimum": True}
```

The [sample JSON](../src/premisewire/samples/visit.json) illustrates the full format. Use strict UTF-8 JSON with unique keys. All fields are required. Unknown fields are rejected.

| Field | Meaning |
| --- | --- |
| `format` | `premisewire/review/1` |
| `digest` | Exact policy and history digest from `premisewire check FILE` or `digest`. Use the same `--step` with check and review for a prefix. |
| `goal` | Declared unsigned input or derived atom |
| `reports` | Ordered array of 1–32 reports with the five fields below |
| `id` | Declared writer and a positive 1–9 digit source number, e.g. `desk:27`. Numbers increase per writer and may have gaps. Leading zeroes are invalid. |
| `atom` | Unsigned input the writer can assert |
| `text` | Original report, following the same 1–512 character restrictions as event evidence |
| `reading` | `yes`, `no`, `unclear`, `withdraw` or `unresolved` |
| `ref` | Qualified withdrawal target or JSON null. Other readings require null. |

A withdrawal can target an active committed assertion such as `event:desk:1` or an earlier report such as `report:desk:1`. These are different records even when they use the same number. A skipped report retains its ID. The target must be an assertion by the same writer on the same input. The engine never guesses which report a correction meant.

The separate decisions object contains only `review_id` and `choices`. The identifier is SHA-256 of the canonical UTF-8 proposal, including report order, goal, snapshot digest, guesses and source text. Each key in `choices` is a report ID and each answer contains `reading` and `ref`. Omitted reports stay unchecked. Submit all current choices on each call. Studio accepts a saved choices file of up to 64 KiB. Choices contain IDs and reviewer judgments. Keep them private. The hash checks consistency and supplies no proof of who approved a reading.

## Interpret the output

| Field | What it tells you |
| --- | --- |
| `status`, `snapshot` | Committed verdict and history digest. Every other verdict is hypothetical. |
| `proposed`, `preview` | The original draft and the combined edits, respectively. The preview retains unchecked guesses. An unresolved reading or invalid withdrawal makes that verdict null. |
| `proposed_issues`, `issues` | Invalid correction IDs and reasons for the original and edited drafts. A bad guess can be repaired. |
| `change` | When both previews exist and differ, one group of reviewer edits sufficient to reproduce the edited verdict. Other guesses stay as proposed. |
| `pending`, `unresolved` | Reports without a choice and those explicitly deferred by the reviewer. An unresolved model guess still needs review. |
| `targets`, `target_text`, `target_literals` | Candidate references by report, their text, and the signed claims of eligible committed events. Eligibility depends on the final readings. |
| `requires_assertion` | Unchecked or deferred reports that must be assertions for the reviewer's withdrawals to be valid. Check these sources before relying on the result. |
| `possible`, `mode` | The exact set of reachable statuses or a conservative superset for large cases. An empty list means the reviewer choices are inconsistent. |
| `settled` | Every valid completion has the same verdict. Use `possible[0]` only when settled. This can be unknown or conflict. Guesses left in the preview may still be invalid. |
| `next` | A report ID worth inspecting. Null when settled, inconsistent or only deferred sources could resolve the remaining uncertainty. Check the other fields to distinguish these cases. |

**A settled goal does not validate all the reports.** A wrong reading can be irrelevant to this question and decisive for the next. A review never yields a packet, receipt or write instruction. Only observations admitted separately through the writer's normal process become evidence. Analysis reasons about logical outcomes even if the current event log is already full.

## How it works

1. Reserve the assertion targeted by each confirmed withdrawal. No intervening correction can use that target in a valid completion. A pending target must have been a yes or no. Either sign disappears when the withdrawal is applied.
2. Process each writer and input separately. Keep the reachable counts of active positive and negative assertions. An open report may add either sign, do nothing or remove one earlier active assertion. Multiple copies matter. Combine writers by taking the union of signs for each input.
3. For up to 16,384 combinations of relevant input states, use one bit per combination and run the same signed rules as the [reasoning engine](semantics.md). A conflict blocks both signs downstream. Each combination is attainable because source and subject are fixed and withdrawals cannot cross groups.
4. Rank inputs by the share of other input combinations where varying that input changes a verdict bit. Prefer fewer remaining reports, then input name. Ask about the newest eligible report on that input first. This heuristic ignores the model guesses. It does not minimize expected human time.
5. For larger searches, propagate necessary and possible support separately. A premise is certain only if its sign is necessary and its opposite impossible. This can keep extra outcomes in the range. Rank variable inputs by remaining report count and name, then retry exact evaluation after each answer.

The [edit explanation](../src/premisewire/review.py) is a separate search. It tests groups of changed readings in increasing size and source order. After 256 unsuccessful subset tests it reports the full set with `minimum=false`. The limit cannot alter the actual preview or stopping decision.

See the [new workflow fixtures](review-results.md) and [archived model replays](review-transfer.md) for inspection counts, baseline comparisons and mistakes that a partial review still misses.
