# Can a small model choose the right release question?

## Design lock

Commit this plan, synthetic labels, language rules, host code, prompts, inference schedule and scorer before running either checkpoint on the study. The score program hashes these inputs, the eligible pilot pairs, model identities and the ordered prompt hashes. Use the frozen design for all calls. Do not change the menu, decision rule or eligibility in response to results. Keep local checkpoints and machine paths out of Git.

**Primary comparison.** On Qwen3 1.7B, compare exact scope selection with and without a typed operation beside the same gloss. Use all 40 held-out questions, four menu rotations per question and the same assignment for the two prompts in a pair. Count correct with both prompts, only the typed menu, only prose and neither. Report the typed minus prose difference separately for each held-out phrasing family. These 160 matched choices are repeated observations of 40 questions in ten groups. Do not treat the rotations as independent samples. The smaller model and development split are secondary.

**Decision rule.** Recommend further evaluation of the typed menu as the default selector only if it improves primary exact accuracy, matches or exceeds the deterministic reader's accuracy and does not increase its fraction of overbroad selections or reduce accuracy on clarification requests. Count ties as no improvement. Otherwise retain explicit caller selection and require confirmation for inferred fields. No outcome justifies automatic release or production deployment.

## Questions and independent reader

[The corpus](phrases.py) contains 16 English paraphrase families. Each has one request for each of four operations. Families stay intact across the 6 development and 10 held-out groups. Questions were authored separately from the [rule reader](reader.py), whose author had the task definition and no access to the question set. Both authors are coding agents. The labels are synthetic and have no independent human validation. Held-out means excluded from rule writing and changes after inference. It does not imply a blind external test or real user traffic.

| Selection | Requested information |
| --- | --- |
| `status` | Current verdict of the required checks |
| `receipt` | Whether the earlier receipt still applies as current evidence |
| `both` | Both of those fields explicitly |
| `clarify` | No supported scope can be selected unambiguously, including requests for release authority |

A reference in background information need not be the requested field. A passing result does not establish that a prior receipt is current. Interpret the request before considering permissions. Neither reader sees the grant, case outcome, expected label, group, split, or any actual job state. The same words can thus be replayed against every permission and capture combination.

## Conditions

- **Rule reader** runs once per question. It has no model, corpus lookup or confidence threshold.
- **Prose** presents four plain-language options. **Typed** adds the exact JSON `select` member to each identical option. All other instructions and context match. The typed prompt is longer. This comparison tests the added operation names and syntax together.
- **Agreement policy** (code key `safe`) takes the four typed choices for one request. If every choice matches the rule reader, return that operation. Otherwise request clarification. This is a conservative candidate, with no guarantee of correctness. Count all four inferences and one final host call.
- Build a deterministic per-question permutation from the request text hash and operation names. Apply all four cyclic rotations so each option occupies each letter once. Pair prompts on the same ordering. Counterbalance which condition comes first and vary the starting rotation. Keep the prompts stateless.

Use the two [pinned MLX 4-bit checkpoints](../transfer/study.py) and verify the [local asset hashes](../transfer/predict.py). With the same literal chat framing and thinking disabled, score only four distinct space-prefixed letter tokens. Take the maximum next-token logit after scaling by one million and rounding to integers. An exact tie yields `clarify` and position `-`. This is constrained classification, with no free generation or fine-tuning. Record the prompt binding, all four integer logits and the input token count for each of 512 calls per checkpoint. Reject changed metadata, altered schedules, duplicate or missing rows, invalid types and invalid lengths. A digest binds the study. It cannot prove inference provenance.

## Scoring and consequences

Report exact decisions, clarification count, decisions returning any action on an ambiguous request, positions, confusion by class, questions correct across every rotation and questions with different choices across rotations. Over-selection requests any unneeded field. Under-selection omits any needed field. A swapped single field counts in both. Clarification requests no fields. For the agreement policy, report accuracy among actionable decisions alongside coverage.

Use the same 18 eligible [pilot pairs](../../docs/pilot-results.md), including supported verdicts with stale receipts. Cross each decision with the four independent host grants `none`, `status`, `receipt` and `both`. The 288 distinct selection × grant × pair paths can be validated once and reused by lookup. All later captures are current during this simulation. Freshness loss, malformed inputs and callback ordering are separate host tests.

- The reference host denies an entire selection if any field is forbidden. Clarification takes precedence and never returns evidence. Check each permitted value against the later verdict or equality of reconstructed receipts. Treat any returned field outside its grant as an implementation failure.
- Compare actual fields with the reference response to the labeled request. Count missing and extra fields, including answers when clarification or total denial was expected. A narrower but mistaken selection can still fit the grant. Count these cases separately. Also report the unrestricted grant alone.
- **Mistaken reliance** is measured as a policy simulation. For permitted requests needing receipt currency, count cases where the new verdict is supported but the old receipt is stale. A strict client requires explicit `receipt_current = true`. An unsafe fallback assumes currency from a returned supported verdict when the citation field is absent. Count mistaken uses under each rule. No model is asked to decide whether to rely, and no person acts on the result.
- Count exact UTF-8 bytes of the raw user text, canonical request and canonical response with no outer framing. Separately include the bytes of every model prompt and two bytes per constrained letter choice as a hypothetical model interface. With local inference these bytes do not cross a network. Report prompt tokens separately. Treat each crossed episode as a fresh invocation for this accounting, even when scored by lookup. Exclude local capture reads, trusted grant and fingerprint delivery, framing and downstream rendering. Normalize by episodes when comparing methods.

## Reproduce offline

Use Python 3.12 with MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1, and local directories containing the pinned assets. The scorer requires Python 3.11 or later and no model.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1
python3 -m experiments.scope.predict 0.6B /local/small > /tmp/scope-small.json
python3 -m experiments.scope.predict 1.7B /local/large > /tmp/scope-large.json
python3 -m experiments.scope.score /tmp/scope-large.json --details
```

Report synthetic behavior and actual measurements separately from buyer demand, field reliability and potential product decisions. The trial makes no estimate of reviewer time or willingness to pay.
