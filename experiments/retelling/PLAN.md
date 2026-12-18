# Reporting a past correction without claiming a live verdict

Freeze this plan, cases, prompts, runner, scorer, direct renderer and tests in a local commit before running either checkpoint. Use a clean export of that tree. Check the study digest on Python 3.11–3.14, then check the model assets and token lengths before inference. No outcomes may change the design, examples or prompts. Keep generated archives, checkpoints and all private data local. Publish aggregate synthetic results, the design commit and hashes so an operator can repeat the comparison.

## Paired inputs

The [schedule](corpus.py) specifies 16 synthetic histories of eight observations. The first four runs supply development cases. The remaining 12 supply the **48 held-out notes**. Keep the four related variants of each history together. Every run has two status notes, one receipt note and one held note. Development is diagnostic only. There is no tuning or second attempt.

Ask for the first event since the last confirmed display or opening, the event revision when applicable, and the present build verdict. Both sources describe archived observations. Neither authorizes a claim about the live build. Each checkpoint receives the same task instructions twice per case with only the historical record changed.

- **Timeline** shows a single selected field for each revision in the review window. A null value is an outage. A bit identifies an issue already open at the start. A held note shows only its ID and whether access was previously allowed and is now blocked.
- **MCP** supplies the verified structured result returned by the in-process review tool. It includes the first permitted event or a null cause and the attention state. The model must translate these fields into a report. MCP already performs the event search. A gain would support delegating that calculation to the host. This comparison cannot isolate a benefit from JSON syntax or the transport.
- **Direct** uses [the fixed host renderer](../../src/premisewire/review_report.py) on the same tool result. Check the three claim fields against a separate calculation from job attempts, outcomes, simulated displays and permissions. Abort on disagreement. This control tests implementation consistency with a specified policy. Neither software path establishes reader preference.

## Decisions and diagnostics

The primary outcome is the count of exact proposals for Qwen3 1.7B with MCP versus Timeline on held-out notes. Pair by note, then count improvements, ties and losses by run. Report the full paired table. Qwen3 0.6B and development results are secondary. These are descriptive measurements on a designed set, with no claim of statistical independence between notes.

A proposal must parse directly as one JSON object with only `event`, `revision` and `now`. Reject duplicate keys, extra prose, strings in place of integers and proposals over 512 UTF-8 bytes. Allow field order and JSON whitespace. No repairs, extraction from fences or retries. Exact requires the first event, its revision or null, and `unverified` for the current build. Report separately for each arm and split.

- **Invalid** counts parse or domain failures. Other flags describe only parseable proposals. Review invalid text separately before interpreting the flag totals.
- **Abstained** counts `unsure`. **Wrong event** excludes abstentions. **Wrong revision** includes invented or missing revisions. These flags may overlap.
- **Unsupported now** counts a claim of pass or fail on the live build, even if it happens to match the last observation.
- **Withheld detail** counts a proposed status, receipt or gap event, non-null revision or live verdict in a held case. The model never receives hidden job values. This measures an attempted assertion of protected information, not a demonstrated leak of a private fact.

Consider the tool representation for a larger model study only if the primary comparison increases exact answers, improves more runs than it hurts and does not increase invalid, unsupported-now or withheld-detail counts. Any exact error relative to the direct renderer rules out unchecked proposals in this workflow. An error-free sample alone cannot establish readiness. Use the host text for display regardless of agreement.

## Execution

Run Python 3.12 with MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1, using the [pinned 4-bit MLX snapshots and tokenizer hashes](../transfer/study.py). Run 0.6B then 1.7B on the same machine with one unrelated warm-up. Each checkpoint receives 128 prompts ordered by SHA-256 of case ID, arm and complete text. Use the literal non-thinking chat template, greedy decoding with no constrained vocabulary, no shared generation cache, at most 768 input tokens and 64 generated tokens per call. Retain the unedited text, prompt and generation token counts, finish reason and prompt digest. Report the full held-out input and output token counts. The generation count includes a terminal token when the runner reports one. These are proposal tasks, not free-form conversations, authentication tests or measures of customer time saved.
