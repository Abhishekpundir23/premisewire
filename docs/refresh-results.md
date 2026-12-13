# What does a fresh answer cost?

A reply was checked at B against an earlier capture A. By delivery time the workflow had reached C. Can a receiver retain part of the proof, confirm the answer at C and avoid sending every case to a reviewer?

**Refresh reproduced a complete restart on every current question.** It transferred fewer bytes than a restart on all 137 synthetic sequences. A conventional binary update sent fewer total bytes on both sets for the joint question. The choice depends on which snapshots the receiver holds and which observations it may see.

- When the receiver can see every changed job and needs the full capture, send a pinned update. Use the newest complete baseline available.
- When the receiver should see only selected evidence, [refresh](refresh.md) keeps the challenge's field selection and skips identical rows already in the earlier reply. Both sender and trusted observer need all three snapshots.
- When the original exchange is missing, restart the challenge. The old verdict alone cannot stand in for a checked reply.

## Reproduce the synthetic study

```sh
PYTHONPATH=src python3 -m experiments.refresh --details > refresh-study.json
```

The detailed file including its terminal LF has SHA-256 `324ed97c486811f4e10e99f82c5997fbf14f51dc11dccc21f1a1e375ef1fefb6`. The [experiment](../experiments/refresh.py) links the eligible pairs from the [same pilot](challenge-results.md#reproduce) into nine A → B → C sequences. It adds eight constructed scenarios at each width from 1 to 16 jobs, using seed 19004 to vary job position. They cover partial progress, completion, a failure, new receipt evidence, workflow-only movement, another passing attempt, a regression and recovery.

Each proposal starts at A's verdict and assumes its receipt is current. Three questions on every sequence ask about the verdict, the receipt or both. The 411 answers share 137 histories. The script checks observed jobs against full A → C replay, both conventional reconstructions against the complete capture, the refreshed exchange against a new challenge, and the two encodings against each other.

## Which answers changed?

| Sequence set | Verdict only | Citation only | Both fields | Neither field |
| --- | ---: | ---: | ---: | ---: |
| 9 pilot | 4 | 1 | 2 | 2 |
| 128 generated | 62 | 15 | 3 | 48 |

Consider a queue that escalates only changes in the requested answers since B. For both fields, refresh, restart and both conventional updates would each escalate 7 of 9 pilot and 80 of 128 generated cases. They missed no answer changes. Escalating every superseded reply would add 2 and 48 cases respectively. Blindly retaining every old answer would miss 7 and 80 changes. The two reported counts are policy simulations. No people were timed.

One of the two stable pilot answers and 16 of the 48 stable generated answers had different receipt evidence at C compared with B. Even when no human reviews a case, replace the proof. Never count an unchanged answer as evidence that the old citation is current.

## Additional transfer for both fields

The units are job observations and total uncompressed message bytes across all sequences in each set. Counts start after the A → B exchange. Each set uses the same job names, identities and snapshots across methods.

| Method | Pilot rows | JSON | Binary | Generated rows | JSON | Binary |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| New A → C request and reply | 15 | 4,203 | 1,270 | 848 | 82,912 | 24,000 |
| One refresh packet | 14 | 2,546 | 865 | 352 | 45,544 | 13,664 |
| Pinned update from A | 17 | 833 | 262 | 1,088 | 40,467 | 11,200 |
| Pinned update from B | 15 | 765 | 244 | 472 | 19,782 | 5,656 |

The receiver reused only 1 of 15 selected pilot rows. Most of the binary reduction there came from removing the second message. On the generated sequences 496 of 848 rows were reusable. A binary refresh used fewer bytes than the update from A on 49 of 128 generated sequences, and fewer than the update from B on 8. Neither comparison favored refresh on any pilot sequence.

The receipt-only question needed just one additional row on the pilot and 23 on generated data. No new rows were needed for 8 and 105 sequences respectively. The fixed 82-byte [PWR1 header](refresh-wire.md#pwr1-encoding) still travels on those exchanges. The verdict-only question had the same row and binary totals as the joint question.

### What the controls assume

- Refresh assumes the sender has kept the request and the receiver has the earlier exchange. Restart sends a new request and reply. Both require A at the receiver and a separately supplied trust anchor.
- The pinned updates are experiment-only controls. Both send workflow metadata and every changed job, reconstruct C, then compare it with a trusted fingerprint. Updating from B additionally requires a complete B capture, which a challenge receiver often lacks. Both still use A to judge its receipt.
- The JSON control is `[attempt,run_status,run_conclusion,mask,rows]`. The binary control packs a two-byte change mask, one [job-style row](challenge-wire.md#binary-form) with the attempt in the ID slot and the workflow phase and conclusion, then all changed rows in index order. Neither carries a proposal or request digest.
- Counts exclude trusted channels and pins, acquiring source data, local storage, packet framing outside the messages, CPU, retries and access control. The experiment does not measure end-to-end network latency or billing.

## What happens when the evidence changes again?

For each question the study tried a stale opening read, an unavailable opening read and an unavailable closing read. All 1,233 checks withheld both the answer and the replacement exchange. The 128 generated sequences each had a further D capture. The closing callback returned D after checking the C proof. All 384 attempts were withheld, including the cases with the same answer. A trusted observer that misses D or a change after the check is outside this guarantee.

## Replay of saved project runs

The first 12 successful workflow runs had 45 sampled observations. Eight runs supplied at least three observations. The 21 overlapping triples match the late replies from the [earlier study](challenge-results.md#project-replay). Python and Node.js agreed on 291 checks over 63 exchanges. The 13 sequences with a fourth observation supplied 39 additional closing-read probes within those checks.

| Method | Job rows for both fields | JSON bytes | Binary bytes |
| --- | ---: | ---: | ---: |
| Restart | 51 | 10,471 | 3,042 |
| Refresh | 21 | 5,809 | 1,911 |
| Pinned update from A | 51 | 2,455 | 690 |
| Pinned update from B | 21 | 1,349 | 420 |

Eight joint answers changed, all verdicts. Thirteen stayed the same, including 11 with changed evidence. The receipt-only question sent 7 rows instead of 21 for a restart. A separate thirteenth run gave two more triples. Both readers agreed on 27 checks over six exchanges and found one changed joint answer. The earlier runs were already known during development. These overlapping samples come from a single successful workflow configuration. They cannot estimate customer error rates, reviewer savings or model accuracy. Private observations remain outside the checkout.
