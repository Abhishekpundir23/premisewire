# Which notes need attention after a policy change?

**321 of 888 authorized note checks required another review.** The other 567 received fresh receipts. Readers withheld 48 more checks after permission was limited or withdrawn. A trusted application comparing the same answers made the same choices without generating portable receipts. A policy change index made little difference to processing time.

The clearest failure came from evaluating both rules on the latest evidence. In the 72 examples where the reviewer's saved history was shorter, this shortcut identified only 66 of 243 necessary reviews. **It missed 177** by dropping the evidence the reviewer originally saw.

## Example

Every job passes, but a rerun changes the cited job records. The new rule says this requires another review. A release summary cites two answers. One still supports release under the pass rule. The other now requires review. Only the second status changes, and the note reopens. A note asking only about another rerun can be renewed. [Try the replay or check the receipts](../../docs/rollout.md).

## Paired cases

We used four saved notes per trial and the same 72 held-out [synthetic histories](../interval/RESULTS.md) for each of the first three scenarios. The notes cover review, release plus review, citation reuse, and rerun plus release. We score a note once even if two goals change.

| Scenario | Trials | Reopen | Renew | Withhold |
| --- | ---: | ---: | ---: | ---: |
| Change the rule with the same evidence | 72 | 66 | 222 | 0 |
| Change the rule and advance the history from its first pass | 72 | 243 | 45 | 0 |
| Add a newline to the source without changing its behavior | 72 | 0 | 288 | 0 |
| Limit access before opening the history | 6 | 0 | 0 | 24 |
| Withdraw while loading or immediately before use | 6 | 0 | 0 | 24 |
| Stop before publication and recompute | 6 | 12 | 12 | 0 |
| Total | 234 | 321 | 567 | 48 |

A note needs review when any of its selected four-valued answers changes. Expected labels come from the job history and [application logic](../contracts/scenarios.py). They encode this decision rule. They do not measure whether human reviewers would agree with that definition. All 216 ordinary trials rejected the old table stamp under the new approval. The whitespace control accounts for 288 renewals, so the overall share of renewals depends heavily on this designed mix.

The shortcut compares the two policies on the latest verified facts for the 288 notes in the second row. We score its flags against changes from the answers at the original opening. It made no unnecessary referrals in this subset. This is a diagnostic control only. Both complete readers compare the old and current facts whenever evidence changes which table row applies.

## Local cost and controls

| Method | Reopen | Unnecessary | Missed | Withheld | Median total ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Schedule every authorized note | 888 | 567 | 0 | 48 | 9.731711 |
| Direct application comparison | 321 | 0 | 0 | 48 | 12.198985 |
| Verify history and compare every selected goal | 321 | 0 | 0 | 48 | 196.716882 |
| Verify history and use the change index | 321 | 0 | 0 | 48 | 196.672085 |

Totals cover 234 trials per method, including authority copies, retries and the final host check. We measured three sweeps after one warm-up on an Apple M5 running Python 3.12.13. Method order rotated. Setup for the two reusable indexes added a median 1.067417 ms combined. Timing excludes example generation, loading and preparing the three tables, scoring, the separate stale receipt check, transport and human review.

Both controls trust the job records and skip receipt verification. The direct check is a good choice for a single trusted service. Both verified methods reconstruct the history and prior decision and generate a report for the receiving service. Their results must agree byte for byte. The default reader compares every selected answer. We saw no useful speed advantage from indexing four small notes.

The interrupted trial discards a complete report before any use. A second computation must match, with exactly one use in the fixture. On three late withdrawals, a previously checked result was ready before access changed. The host compared current authority and recorded use under the same lock. No checked result was used after withdrawal. This simulation does not test recovery from a machine failure during a database commit.

## Independent readers

For the 216 ordinary trials, Python uses prepared tables and the change index. Node.js uses raw table bytes and a direct recheck. Each verified 216 reports, reopened 309 notes, renewed 555, rejected 216 reports after a permission epoch change and withheld 216 reports on final withdrawal. The [optional OPA check](peers.py) rebuilds the three approved tables from their exact rule sources first. The readers then use the same table bytes as the offline run.

## Reproduce

From a checkout with Python 3.11+ and Node.js 22+, use the following commands. The first line of JSON with detailed results has SHA-256 `56076a5e77a3d45bdbf7a9745e60663fd287faa86e3d606e69dae159f0a3a52e`, including LF. Timings vary.

```sh
export PYTHONPATH=src
python3 -m experiments.rollout --details
python3 -m experiments.rollout --measure
python3 -m experiments.rollout.peers
```

To verify the three builds with the trusted local executable, [prepare OPA](../../integrations/opa/README.md#reproduce-locally), set `opa` to its absolute path and run in the same shell.

```sh
python3 -m experiments.rollout.peers --opa "$opa"
```
