# Held-out policy transfer study

## Question and design

Can a small local model that reads one report at a time preserve a decision under a new policy? Does running the same extracted reports through PremiseWire change the verdict compared with a conventional rule checker?

Freeze this plan, [cases](cases.json), [prompts](study.py), [runner](predict.py), [checkers](checkers.py), [agreement controls](agreement.py) and [scoring](score.py) in a separate commit before running either model. The runner records a SHA-256 fingerprint over those seven files. Every prediction names the SHA-256 of the full rendered prompt. Retain both option orders and the first complete runs, including negative results. Log any execution failures. Do not tune on these results or substitute one order for the other.

The [earlier release experiment](../paired.md) is the development reference. No calibration, training, prompt examples or warmup uses the transfer policies. A separate fixture author wrote the cases without seeing prompts or predictions. The study team knows the policy designs and validates their labels before inference. This is a synthetic project holdout. It cannot rule out similar material in model training.

## Inputs

Each of three new policies has 20 histories, five for each of supported, refuted, unknown and conflict. The booking case tests a negative premise. Translation has an override. Repair includes a disputed intermediate condition. Each policy contains an intermediate rule and can produce both goal signs. A constant verdict scores 15/60. The cases are designed examples within three workflows. Treat results as descriptive and paired, without extrapolation to other teams.

All 227 reports have distinct wording. There are 129 affirmative reports, 63 negative, 20 inconclusive and 15 withdrawals. Seven more reports cite an earlier report without withdrawing it. In nine cases, removing the latest assertion on the same subject instead of the specified target changes the verdict. Both checkers must reproduce every gold verdict before inference.

The host provides report IDs, writers, subjects, plain-language questions and any explicit reference ID to both methods. Reference detection and identity resolution are outside this test. The extraction prompt includes the cited text when present. Neither method sees gold labels, expected verdicts, opaque case IDs or a host-provided operation. All inputs are invented. No customer messages or model weights belong in this repository.

## Fixed conditions

Run both Qwen3 checkpoints locally on the same machine, in order of increasing size. Use the pinned [0.6B MLX snapshot](https://huggingface.co/Qwen/Qwen3-0.6B-MLX-4bit/tree/173234aa840d113125e9f2271100ddbaf16c9620) and [1.7B MLX snapshot](https://huggingface.co/Qwen/Qwen3-1.7B-MLX-4bit/tree/21457c6f51ed54a7c16e988c0844db973815c137). Verify the seven inference files per checkpoint before loading. Use Python 3.12, MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. These models share a family. Two sizes do not establish generality across architectures.

Use the same literal chat framing, an empty thinking block and an answer prefix for both sizes. Take the highest next-token logit among five space-prefixed single letters A through E. Do not sample, retry or generate explanations. This prevents malformed answer syntax by construction. The runtime verifies each candidate is a distinct single token.

1. **Direct.** One request per history gives the model the policy in IF/THEN form, four-state semantics, subject definitions and all reports. Choices in order are supported, refuted, unknown, conflict and abstain.
2. **Extract and check.** One request per distinct report prompt classifies yes, no, unclear, withdraw or abstain. Both consumers get exactly the same predictions. One uses an independent recursive Python checker over active reports. The other constructs writer-local events, sends PWB1 packets and evaluates the merged history. The checkers share parsed policy declarations and metadata validation.
3. **Order sensitivity.** Repeat both methods once, rotating the five options left by two places so every label moves. Report these results separately. The unrotated order is primary.

A reference alone does not retract anything. A withdrawal needs an active same-writer, same-subject target. IDs count reports, including skipped reports. The interpreter maps these IDs to committed event IDs. An unclear report contributes no observation. An abstention defers the entire structured verdict. Invalid targets take priority over abstentions. A goal with insufficient information is a valid unknown outcome.

## Measures

- Count exact verdicts out of all 60 cases. Include invalid histories and abstentions as incorrect. Report both separately. Coverage counts only four-state verdicts. A false approval is a supported prediction on one of the 45 non-supported cases. Also count paired wins and checker disagreements.
- Report each policy and overlapping groups containing withdrawals, inconclusive observations, or surviving opposite assertions from different writers. Count correct structured verdicts despite extraction errors, exact label matches and confusion by gold label.
- Time serial calls with a monotonic clock, from encoding the rendered string through reading the selected scalar. Exclude model load, the one unrelated warmup per model, prompt construction, checking, scoring and I/O. Alternate which method comes first by case. Cache only byte-identical full prompts within one model and order. Here all 60 direct and 227 extraction prompts per order are unique. Count actual model input tokens and calls. Each call selects one answer, with no follow-up decoding step. The two structured consumers share the same cost. Timings are single-run observations.
- Compare both orderings at report and verdict level. As secondary controls, defer unless all report labels agree, unless both final verdicts agree, or unless **every combination** of independently choosing either reading of each report agrees on one valid verdict. Check both consumers on every combination. Above 256 combinations, defer the mixed check. The longest case has six reports so no such deferral is expected. A common wrong reading can still survive all three checks. These controls use both extraction runs and no new inference.

## Reproduce

Use the checkout root and an isolated environment. To prepare the optional MLX environment on Apple Silicon, install the three package versions specified above. Download only the named snapshots to a cache outside the repository. This example uses the public model hub with no model service. Network access is only needed to acquire the packages and snapshots.

```sh
export PYTHONPATH=src
python -m unittest discover -s tests -p 'test_transfer*.py'
python - <<'PY'
from huggingface_hub import snapshot_download
from experiments.transfer.predict import FILES
from experiments.transfer.study import MODELS
for name, spec in MODELS.items():
    print(name, snapshot_download(spec["repo"], revision=spec["revision"],
                                  allow_patterns=list(FILES), token=False))
PY
```

Use the printed paths for the local runs. Write new outputs to a separate directory, preserving any reference archives.

```sh
python -m experiments.transfer.predict 0.6B /path/to/smaller/snapshot > /tmp/small-run.json
python -m experiments.transfer.predict 1.7B /path/to/larger/snapshot > /tmp/large-run.json
python -m experiments.transfer.score /tmp/small-run.json --details
python -m experiments.transfer.score /tmp/large-run.json --details
```

Only the predictor requires MLX. Each archive row stores the full prompt digest, selected letter, input token count and elapsed microseconds. Offline scoring rejects a changed study, unknown model, missing order, reordered predictions or malformed records. It recomputes labels and verdicts from the recorded letters. Timing and token counts are recorded measurements, not independently recovered from the letters.
