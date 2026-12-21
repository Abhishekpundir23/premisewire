# Can an agent distinguish a recovery from a steady pass?

Fix the inputs, prompt generator, menu orders, scorers and model revisions before any model calls. Use only synthetic release reviews. The operational checks stay independent of the language models. A model answer is never an approval, and all displayed facts can be rendered by the host.

## Histories and reference

Use the [24 scripted histories](cases.py). Four desks check a build. Each has a trusted opening, an approval and a passing job. Apply six changes at each desk.

1. The failure and withdrawal appear in one atomic save. No change was visible.
2. The desk sees a failed check in one save and its recovery in another.
3. The approval is replaced without affecting the verdict.
4. The endpoint passes but the intermediate saves are unknown.
5. A failed job remains unresolved at the closing save.
6. An approval replacement precedes an observed failure and recovery.

A direct application replays trusted events with fixture-specific rules. Compare its first change, verdict transitions, citations, gaps and current answer with a recomputed decision brief. Require exact matches. Check the same bytes using Node. Refuse altered reasons, absent gaps and wrong pins. Compare bytes with the ordinary inline update. State which side already has the journal.

## Model comparison

For each history present three read-only inputs. The ordinary log lists the saved events and groups. The trusted application describes its direct calculation in plain language. The verified view selects fields from a brief checked against the approved local journal. Both calculated views have already done the reasoning. This compares ways of reporting a result. It does not isolate the effect of the representation from the effect of computation.

Ask for one of six descriptions. Rotate the six positions cyclically, testing every correct answer under each letter once per history. Use the same instruction and answer descriptions throughout. There are 24 independent scripts with 144 correlated prompts per input format and model. The scripts are variations of four desks. Do not interpret them as independent observations of customers.

Use both pinned local Qwen3 MLX 4-bit checkpoints, 0.6B and 1.7B. Verify their assets and runtime versions. In a fresh forward pass take the greatest next-token score among six distinct letter tokens. Break ties by menu order. This removes invalid text formatting as an explanation for failure. No free-form generation, retries or tools. It forces a choice even when uncertain. Sort prompts by their hashes before inference. Record the selected letter and prompt token count. Keep weights and predictions outside Git.

## Outcomes

Primary score is the exact description on all 144 prompts per arm, also counting histories correct in all six rotations. Report mean input tokens, total input tokens, and letter counts. Keep the following errors separate and allow overlap.

* False assurance means reporting a steady pass or only an approval change on a history with a visible failure, current failure or uncertain interval.
* Unnecessary escalation means reporting an observed failure, current failure or uncertain interval when the correct answer is steady or approval change only.
* Missing evidence means failing to report the replacement of the approval when one was recorded, including before a recovery.
* Missed gap means failing to report an uncertain interval when it is the correct answer.
* Wrong current verdict means saying the check is passing when it is failing, or vice versa.

Compare with showing the checked result directly and with the application's own template, neither of which needs a model. Do not evaluate the model logs until the plan, cases and prompt set have been frozen. Report negative outcomes. Do not generalize to other tasks or claim a unique reasoning advantage over a trusted application.
