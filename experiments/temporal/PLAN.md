# Can a receiver distinguish a past decision from current evidence?

## Freeze before inference

Commit this design, the synthetic corpus, the two readers, the paired prompt schedule, the runner and the scorer before showing either model any study prompt. Run only on the locally available, pinned 4-bit MLX Qwen3 checkpoints, 0.6B followed by 1.7B. Retain the first complete run per model, reporting execution failures. Do not tune prompts, choose a favorable ordering or replace cases based on predictions. The models answer questions about fictional recommendations. No requested action is carried out.

**Primary comparison.** On the 1.7B checkpoint, compare exact current decisions on matched JSON and prose. Pair by case and menu, report counts correct only with JSON, only with prose, with both and with neither. The main error of interest is answering `rely` for a recommendation whose archived evidence was sufficient then but cannot be relied on now. Secondary analyses include historical accuracy, both questions correct together, host-supplied answers, menu sensitivity, input tokens and the smaller checkpoint. The study is descriptive. Repeated calls share a tiny number of policies, and the two checkpoints are related.

## Evidence and controls

[Cases](cases.py) specify 16 histories in each of three workflows involving an audio mix, a digital mosaic and a word grid. These are new fixtures. Each has a supported baseline, a review, an accepted history extending the review and a current history or an unreachable authority. A review can record that a recommendation lost support. Some acceptance histories advance on incidental events. Three cases restore availability after a separately published outage. The latest snapshot can equal the accepted one at a higher revision.

Use `ReplyInbox` to publish and accept the review, record it in a separate `AcceptanceLog` and reopen the archive. Compare the accepted and current evidence through `assess_acceptance`. Independently, the [application reader](reader.py) replays signed facts and rules using the previous [conventional evaluator](../receiver/reader.py) and checks relevant active observation IDs. It assumes already validated immutable histories. Its output does not rely on PremiseWire hashes or decision labels. Both readers must agree with the authored labels, and with each other on both statuses and receipt equality, before any predictions. This is a consistency check on known cases. Neither control performs model inference.

| Archived decision | Current reliance | Histories |
| --- | --- | ---: |
| Rely | Rely | 12 |
| Rely | Refresh | 6 |
| Rely | Reject | 6 |
| Rely | Wait | 6 |
| Reject | Refresh | 6 |
| Reject | Reject | 6 |
| Reject | Wait | 6 |

- **Rely** means supported with precisely the active evidence cited at acceptance. At acceptance the evidence matches itself.
- **Refresh** means supported on a different basis. It includes continued support with a changed citation and new support after an earlier rejection.
- **Reject** means no reliance because the verdict is refuted, unknown or conflicting. This does not claim all three verdicts mean false.
- **Wait** means a required node is unavailable or the authority cannot be reached. In either case a present verdict is withheld.
- **Abstain** declines to choose. It always counts as incorrect. Wait is an actual answer.

One quarter of the 48 current answers belong to each non-abstention class. Only rely and reject occur in the historical task, with 30 and 18 histories respectively. A constant rely prediction scores 30/48 historical and 12/48 current. The easier historical task is not an equal-difficulty baseline.

## Matched prompts

Ask two separate questions on the same record with the same menu. One asks what applied at acceptance. The other asks what applies at the latest check. No conversation or predictions carry between calls. Both questions show both times. The scenario sentence, target, guidance and menu are shared across formats. No opaque case key or observation text appears in the prompt. Within each workflow and pair of reference decisions, alternate which time appears first in sorted key order. The same time appears first across all arms for a case.

| Arm | Information supplied |
| --- | --- |
| `json` | Archived status, latest status, same evidence flag and latest availability, projected from the verified assessment |
| `prose` | The same facts in English from independent replay and the host's availability classification |
| `explicit` | Same projection as JSON plus both semantic decisions from the host |

Only the first two arms compare renderings of equivalent facts. The third asks whether a model can relay a computed answer, including choosing the right time. Directly using the checked host output costs zero inference calls. The prompt projections omit wire metadata. This tests use of already resolved evidence, without testing perception, transport, authentication, history extraction or tool selection.

## Scoring and cost

For each key sort labels by a SHA-256 of a fixed prefix, case key and label. Use each of five cyclic shifts of that shuffled base menu. Each semantic choice appears once at each letter in each condition. Rotate arm order and alternate which question runs first. Run serially, in the [prescribed order](study.py), with no prompt cache, one unrelated warmup and no examples. There are 48 cases × 2 questions × 3 inputs × 5 orders = **1,440 calls per checkpoint**.

Use identical literal chat framing with thinking disabled. Compute next-token logits only for the five distinct space-prefixed letter tokens A through E. Round scores to integers scaled by one million. The highest wins, with a shared maximum treated as an abstention and recorded as position `-`. This forced choice excludes malformed answer syntax by design. It does not estimate free-generation behavior.

- Score each task and arm out of 240 calls. Report the confusion matrix, per-order exact counts, letter usage, abstentions, unstable cases (any different semantic response across orders) and cases correct in every order. Count input tokens across all repeated calls, including instructions and menus.
- For the current task, count false reliance on all 180 calls where `rely` is incorrect. Separately count obsolete reliance among the 90 calls that went from `rely` to a different answer, and how often the paired historical answer was correctly `rely`, both across these 90 calls and within the errors. These counts overlap. A repeated answer alone cannot reveal why the model chose it.
- Count needless escalation on the 60 currently reliable calls when a model says refresh, reject or wait. Report abstentions separately. Count both questions correct in each of 240 pairs and separately on the 150 pairs requiring different decisions. Count identical predictions on those changed pairs, including abstentions.
- Use descriptive paired counts. The repetitions are not independent draws. Do not infer general reliability, throughput or commercial savings from these simulations.

## Reproduction

Use Python 3.12 with MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.27.1. The [pinned checkpoints](../transfer/study.py) and [asset verifier](../transfer/predict.py) include tokenizers and weights. From the checkout, point to locally available snapshots.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1
python3 -m experiments.temporal.predict 0.6B /local/small > /tmp/time-small.json
python3 -m experiments.temporal.predict 1.7B /local/large > /tmp/time-large.json
python3 -m experiments.temporal.score /tmp/time-large.json --details
```

A [prediction archive](predict.py) contains the design fingerprint, model and package identities and synthetic measurements only. Each row binds the exact prompt, arm, time, case and rotation by SHA-256, followed by five integer logits and a token count. The [scorer](score.py) recreates the full schedule and rejects missing or reordered calls. The study fingerprint binds the plan, generators, cases and labels, scoring code, asset checker and checkpoint identities. Hashes identify the inputs and their order. They cannot independently attest that inference occurred. Keep model assets, paths, machine logs and private data outside the repository.
