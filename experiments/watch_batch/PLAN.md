# Can a reviewer choose an evaluation method before computing the answers?

We fixed the following selection rule after the [0.55.0 watch study](../watch/RESULTS.md) and before trying new schedules. The old 120-layer reversal case motivates the change. It is a development case. This is a local plan, without independent registration.

## Rule

Use only a checked suffix and the watched dependency graph. Let N count new publications including gaps. Let R count all rules for all heads on paths to any watched question. Count a shared rule only once.

For each publication, start from every input mentioned by an assertion or by the target of a withdrawal. Ignore signs. Follow all paths forward within the watched graph, including inactive rules. Count every rule of each reachable head once, including the opposite sign. A same-publication withdrawal still counts the possible effect. Sum these counts as P. This is an upper bound on the number of logical rule checks under incremental evaluation.

Choose batch when **N ≥ 8 and P ≥ 8 × N and P ≥ 4 × R**. Otherwise choose incremental. An implementation may short circuit an impossible choice. No verdict, evidence wording, trial timing or output is available to this rule. Leave thresholds fixed through the experiment.

## Evaluation

Use new deterministic schedules covering short and long deliveries, selective inputs, shared inputs, repeated proof replacement, inactive paths, grouped saves, gaps and reversals. Keep the 0.55.0 examples separate. Publish the scripts, counts and per-case timing results, including losses.

For each workload check that forced incremental, forced batch and automatic evaluation produce identical reports and receipts. Check against independent full visibility and receipt queries, including a later correction. Reject a mismatch before interpreting timing. Compare the same verified transfer and receipt work, with the automatic method paying for selection. Rotate execution order after a warm-up. Take at least nine timed repetitions per mode and use medians. Report the sum of per-workload medians for each fixed method, automatic and the lower of the two fixed medians per case. Count how often the selected fixed method lost, its excess time in those cases and automatic overhead relative to always invoking the chosen method directly. Treat small differences as noisy. The case mix does not estimate customer traffic. Any future threshold change needs another evaluation.
