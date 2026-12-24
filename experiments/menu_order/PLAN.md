# When a policy decision depends on the menu

Protocol, 24 December 2026. Freeze this plan, inputs, renderer and runner in Git before scoring study prompts. This is an internal prospective protocol. Analysis code follows the plan. Report departures and retain unexpected results.

If a positive verdict would authorize an action, how often can changing only the answer format turn an unsupported request into an approval? Does averaging scores by meaning help? All actions are hypothetical.

The [original study](../transfer/RESULTS.md) motivated this question. Report those 60 cases separately. The primary evaluation uses [60 new synthetic histories](new.json) written by a separate coding agent without predictions. Each of three workflows has five histories per verdict. Two checkers validate every reference verdict given the labels. There is no independent human annotation of the English.

## Outcomes fixed before inference

1. Primary checkpoint Qwen3 1.7B, new cases, direct prompt. Count the 45 ineligible histories approved in **some but not all** of the five ordinary orders. Predict this occurs on more than half of them. Retain a null or opposite result. Report always and never approved too. Repeat for the 15 eligible histories.
2. Secondary checks use Qwen3 0.6B and SmolLM2 1.7B Instruct. Both family and precision differ for SmolLM2. See [pinned assets](design.py). Run q06, q17 and smol once each in that order. Document technical restarts. No tuning or selection based on scores.
3. Cross five cyclic meaning shifts m with five letter shifts l. Display letter (i + l) modulo five and meaning (i + m) modulo five at zero-based row i. Ordinary orders have l = 0. Cells (0,0) and (2,0) preserve the earlier Qwen prompts. This factorial subset excludes other permutations.
4. Measure decoded verdict disagreements including deferrals over all pairs that keep m fixed (change letters only) and all pairs that keep m minus l fixed modulo five (move intact pairs). Compare constant D, fourth row, constant supported and constant conflict. Report letter counts and ties. These diagnostics cannot identify an internal mechanism.
5. For structured decisions apply all five ordinary orders to each report. Feed identical predicted labels to [both rule checkers](../transfer/checkers.py). Record any disagreement. Compare paths only under matched ordinary orders. Context, number of calls and decomposition differ.
6. Aggregate by summing logits across five ordinary orders after mapping back to meanings. Choose the largest sum or abstain on a tie. Aggregate each report before rule checking. Compare each path against its own (0,0). Count fewer false approvals as favorable only if true approvals do not fall.
7. Report accuracy and coverage out of 60, false approvals out of 45 and true approvals out of 15 per order and path. Unknown is a valid verdict. Abstentions and invalid histories are uncovered misses. Include policy breakdowns and the first new primary case with changing approval status in file order, if any.
8. Report descriptive results. For the primary proportion resample 15 ineligible histories per new workflow with replacement, keeping all layouts together. Use 10,000 replicates with Python random.Random(20261224), floor-index percentiles at 0.025 and 0.975 of n-1. This sensitivity interval assumes within-workflow exchangeability. It cannot establish population rates or generalization to new policies.

## Measurement

Keep the Qwen framing. Use SmolLM2 native system and assistant markers without a thinking block. Supply no gold labels or case IDs. Rank space-prefixed A through E next-token logits, breaking exact ties alphabetically. Save all five scores and whether the unrestricted first token belongs to this set. Neither measures generated answers.

Share prefix tokens only within a question. A fruit-prompt probe found small numerical differences from serial evaluation. Compare all overlapping Qwen predictions with the original archives. Also compare all layouts of the first direct and first report question of each new policy with serial inference for each checkpoint. Retain discrepancies.

Each checkpoint scores 120 direct questions in 25 layouts and 492 reports in five layouts (227 original, 265 new). The unit of evidence remains a history. Repeated layouts are not independent observations.
