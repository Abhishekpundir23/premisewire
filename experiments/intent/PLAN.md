# Does asking for one field at a time improve a release review?

## Design lock

Commit the new questions, labels, prompts, aggregation rules, host adapter, decision criteria, budgets and scorer locally before inference. Run from that commit. Use the same pinned local checkpoints, environment and English rule as the [earlier study](../scope/PLAN.md). Do not tune on any of these questions. Publish the synthetic prediction archives and scored observations separately from the design. Keep weights, local paths and project CI observations outside Git.

A separate author wrote the [64 messages](corpus.py) without opening the previous corpus, rule code or study files. The author had seen a few examples and high-level findings from the earlier study in the conversation. The author and study implementer are coding agents. No human has certified the labels. The first four families form the development set. The remaining twelve are held out for the primary comparison. Each family includes one `status` request, one `receipt` question, one `both` and one `clarify`. Clarify includes unsupported, cancelled or ambiguous requests. A receipt is current when the earlier proof still applies to the required checks. A verdict concerns the state of those checks now. Neither grants release authority.

The rule predates this corpus. Families include quoted speech, changes of mind, context, exclusions and unsupported questions. Exact question copies from the previous trial are forbidden. The split protects against changes after inference. It does not represent blind external validation or customer traffic.

## One choice per question

For each checkpoint, pair the following conditions on the same request and the same context. The models receive no grant, job evidence, label, split, family name, earlier predictions or decision by the rule.

- **Menu** uses the previous typed English descriptions and JSON operations. Assign each option to each answer letter once, using all four cyclic shifts of a permutation derived from the request hash. For each label sum its four integer logits after mapping letters back to labels. Pick the maximum, with ties going to `clarify`.
- **Fields** asks three separate yes/no questions. Does the reviewer want the current verdict? Do they want receipt currency? Is their request ambiguous or outside the two operations? Use both arrangements of yes and no for each, for six calls. Sum the two scores per meaning. A tie yields `unsure`. Require a clear no for ambiguity, at least one yes for the requested fields and no unsure judgments. Otherwise clarify. Use the same [adapter](../../src/premisewire/intent.py) as a caller.
- **Rule** applies the unchanged [English reader](../scope/reader.py) once, without a model.

Both model methods give every answer meaning the same number of turns at each letter position. This cancels a constant additive letter preference. It cannot remove interactions between wording and position. This comparison changes both the decomposition and the wording, number of calls and output alphabet. It does not isolate a single mechanism.

Use Python 3.12, MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. Verify [Qwen3 4-bit checkpoint](../transfer/study.py) and tokenizer hashes before loading each model. The bound schedule sorts by prompt-task hash. The same literal chat format disables thinking. Score distinct, single-token space-prefixed letters only (A–D or A–B) and round the next-token logits times one million to integers. Use a single unrelated warm-up, stateless calls with no sampling, no retry selection and no early exits. Record the prompt key, scores in letter order and input token count. The 640 calls per model are capped at 1,152 input tokens per method per request and six calls maximum. Exact input lengths may be checked before inference. Abort on budget overrun or changed design.

## Primary comparison and decision

On **Qwen3 1.7B, 48 held-out questions**, compare exact choices in the menu and fields conditions. Count both correct, menu only, fields only and neither. Report the net change per four-question family. Give each question one vote. Treat development results and the 0.6B model as secondary. Never pool rotations, permission scenarios or checkpoints as independent observations.

Prioritize further testing of per-field proposals only if **all six** conditions hold on the primary set.

1. Exact choices exceed menu and match or exceed the rule.
2. Choices requesting an unnecessary field are fewer than menu and no more frequent than the rule.
3. Correct actionable choices match or exceed the better baseline. A correct clarification is excluded.
4. Clarifications on actionable questions do not exceed the larger baseline count.
5. Incorrect actionable agreements with the rule are no more frequent than with the menu.
6. Total input tokens are at most 125% of menu tokens. Count every invocation.

No result permits automatic use, public release or an inference about customer savings.

## Diagnostic measures

- Report action coverage, correct actions, extra and missing field counts, decisions with either error, unnecessary clarification and acting when clarification was expected. Swapping fields produces both errors. Report total calls and input tokens separately.
- Count questions where the raw menu winner changes across the four rotations. For each binary question count changes on flipping A and B. Report final changes under simultaneous reversal of all three mappings and across all eight combinations of the already recorded votes. These have different numbers of opportunities to change. They diagnose sensitivity and do not enter the primary score.
- Reuse the [18 eligible pilot pairs and four grants](../scope/PLAN.md). Before confirmation, check all 288 distinct host paths against the full capture, then count by lookup. For each proposal record extra and missing returned fields, outside-grant fields, unexpected answers on denials and stale-citation reliance under the earlier explicit and fallback client policies. An overbroad proposal may be denied. A mistaken narrower choice can satisfy a grant.
- Separately exercise exact confirmation against all four choices on each path (1,152 checks). A mismatch must fail before loading evidence. A match must produce the original host outcome, including denials and clarifications. As a deliberately fallible proxy for a second reader use the pre-existing English rule, which sees only the original request. Count agreements, shared mistakes, blocked correct and wrong actions, and extra returned fields under agreement. Gold is used only for scoring. This is a simulation of correlated errors. The rule is neither independent human approval nor permission to access data.

The fingerprint binds the earlier study, host and corpus, new study code, plan, checkpoints, labels and every scheduled prompt. The scorer checks the binding, schedule and shape of predictions. Digests alone cannot establish inference provenance.

## Local reproduction

Use a checkout with the above packages and separately acquired, verified asset directories. The scorer itself needs only Python and the repository.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -m experiments.intent.predict 0.6B /local/small > /tmp/intent-small.json
python3 -m experiments.intent.predict 1.7B /local/large > /tmp/intent-large.json
python3 -m experiments.intent.score /tmp/intent-large.json --details
```
