# How should a receiver respond to a correction?

## Decision and primary comparison

A downstream agent already has a supported recommendation. A colleague changes the record. Can a small local model choose the prescribed review step? Can the host handle that step directly?

The **primary outcome** is exact review steps across 360 calls to the 1.7B checkpoint per format. Compare the four-field JSON projection of a verified trace against a plain-language summary of the same four fields produced by an independent reader. Pair calls on the same case and menu. Count wins in each direction. Report negative and mixed results. The smaller checkpoint, the full history, the full local tool response, per-order results and the six-call aggregate are secondary.

Commit this plan, corpus, readers, prompts, runner and scoring code to the private repository before either model sees a study prompt. Keep the first complete run for each size. Record execution failures, if any. No examples, calibration, retries for low scores or selection of the best order. All observations are invented. They test three designed policies, two related checkpoints and one narrow read-only task.

## Cases and answers

[The corpus](cases.py) contains 20 new paired histories for each of parcel dispatch, workshop scheduling and catalog publication. Cases include shared dependencies, negative premises, alternative support, a dispute followed by a withdrawal, missing writers and unrelated outages. The author specified a later status and review step for each pair independently of the evaluators. The host checks these against both implementations before inference. A disagreement stops the run.

| Step | Cases | Rule |
| --- | ---: | --- |
| keep | 12 | Still supported with a current receipt |
| refresh | 12 | Still supported with a different receipt |
| withdraw | 12 | Refuted |
| pause | 12 | Unknown (6) or conflict (6) |
| request | 12 | Target or required ancestor unavailable, no verdict |
| abstain | 0 | Model declines to choose a step |

Each workflow contains four cases of each required action. Six additional outages outside the target's dependencies leave it assessable. A constant required action earns 12/60. An answer of `abstain` is always scored wrong. A prescribed `pause` or `request` is a concrete step.

## Information and host computation

Every prompt names the target, says it was supported earlier, explains receipt relevance and contains the same menu for that rotation. Opaque case keys and expected steps are excluded. Event signs and references are already resolved. This is a test of acting on structured evidence. It does not test reading a natural language report, acquiring evidence, calling a tool or carrying out a change.

| Input | Preparation | Work left for the model |
| --- | --- | --- |
| history | [Independent renderer](reader.py) gives scoped rules, earlier events, additions and unavailable writers. No free-text comments or sender permissions. | Replay withdrawals and rules, follow dependencies, compare active IDs and choose a step. |
| trace | Construct a complete trace, replay it against trusted histories and project earlier and later verdicts, receipt equality and missing sources. | Map four JSON fields to a step. |
| summary | [Independent replay](reader.py) follows signed evidence and compares active IDs. Express the same four fields in prose. | Map the same information to a step. |
| mcp | Start the in-process trace reader and use its full `inspect_decision` result. This includes state, hashes and explanatory information. | Interpret an actual tool response. No transport or tool selection. |

Only trace versus summary isolates the rendering of matched decision facts. The other two contrasts change both the amount of information and the division of work. All sources are validated and fixed across arms. Identical projections are processed again and count toward actual cost.

Two controls bypass inference. [PremiseWire](../../docs/followup.md) verifies the entire supplied trace before returning a step. The independent reader applies a short routing function to its own replay of the target. It assumes the policy and immutable writer prefixes are already validated and does not check permissions or packet integrity. Agreement is an implementation check on this corpus. It cannot show a verdict advantage over conventional software.

## Inference and scoring

Use the [same pinned Qwen3 MLX 4-bit snapshots](../transfer/PLAN.md#fixed-conditions) and asset checks as the prior transfer study. In order, run 0.6B then 1.7B offline on one machine. Use Python 3.12, MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. One generic warmup precedes each run.

[The schedule](study.py) uses all six cyclic left shifts of the menu. Each label occupies every letter once per case. Each arm runs first 15 times per pass and per menu. Run serially, with no prompt cache, 60 cases × 4 inputs × 6 orders = 1,440 calls per checkpoint. With literal chat framing and an empty thinking block, take the maximum next-token score over six distinct space-prefixed single tokens A through F. Store all six scores as integers scaled by one million. A tied top score counts as abstention and letter `-`. Constrained decoding prevents invalid output syntax by construction.

[The scorer](score.py) reports each order and the pooled single calls separately from the six-call control. For that control sum each action's scores over all six menus and choose the highest sum, abstaining on ties. Every action receives each position once, cancelling a constant additive bias per letter. This costs six calls per decision and cannot remove context-dependent bias.

- Count correct steps and abstentions out of 360 calls per arm. An unstable case has at least two different semantic answers across orders. Count cases correct in every order out of 60.
- Count a missed review when the model says `keep` on any of the 288 calls requiring another step. Count false support when it says `keep` or `refresh` on any of 216 calls without current support, including unavailable sources. These error sets overlap.
- Report confusion counts, letter usage, distinct prompts, aggregate prompt tokens, total and median elapsed microseconds. The 360 calls share histories, and repeated projections can be identical. Use descriptive paired counts, without treating calls as independent samples or extrapolating commercial savings.

[The runner](predict.py) records wall time from tokenization through synchronized retrieval of the six logits. Exclude checkpoint validation, load, warmup, rounding, prompt construction and archive I/O. Measure host operations separately once per case per run before inference, including ledger rendering, conventional replay and routing, trace creation, verification, projection, follow-up, tool startup and tool call. Follow-up already includes verification. Exclude cross-checks and final formatting. Floor elapsed times to whole microseconds. Measurements on one shared machine describe this run only.

## Reproduce

From the checkout, supply locally available verified snapshots to the optional MLX runner. The scorer itself requires only the standard library and PremiseWire.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1
python3 -m experiments.receiver.predict 0.6B /local/snapshot-small > /tmp/receiver-small.json
python3 -m experiments.receiver.predict 1.7B /local/snapshot-large > /tmp/receiver-large.json
python3 -m experiments.receiver.score /tmp/receiver-large.json --details
```

Each archive carries a SHA-256 over the study file digests, checkpoint identities and shared asset validator. Each row binds its case key, arm, rotation and full prompt by SHA-256, followed by six scores, input token count and elapsed microseconds. The scorer reconstructs the full ordered schedule and rejects inconsistent bindings. Checksums identify records. They do not independently prove a model ran. Never commit model files or local inputs.
