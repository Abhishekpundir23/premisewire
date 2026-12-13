# What should the application display when an agent disagrees?

A desk with a verified answer can show it directly. A team that also receives agent proposals may want to know which proposal fields disagree. The [brief](brief.md) does both. We compared that approach with accepting a proposal as written, hiding the answer on disagreement, directly displaying a fresh check and a conventional application that falls back to its own check.

**The three readers that displayed a checked answer agreed on every trial.** The application-specific reader was faster on prevalidated histories. The brief adds an interoperable citation, an explanation and a comparison. This study does not establish a reasoning advantage over conventional code.

## Replay 1,440 current choices

Use the current half of the [frozen temporal trial](../experiments/temporal/RESULTS.md). Both checkpoints answered the same 48 histories in three formats and five menu orders. The harness validates all 2,880 prompt bindings, keeps the 1,440 current choices, and supplies correct request, time, node, revision and citation fields. Only the proposed decision comes from a model. This is a retrospective replay. There was no new inference.

| Reader | Exact claim | Wrong decision shown | Answer withheld | False reliance | Obsolete reliance |
| --- | ---: | ---: | ---: | ---: | ---: |
| Display the proposed decision | 684 | 717 | 39 | 235 | 125 |
| Require an exact match or withhold | 684 | 0 | 756 | 0 | 0 |
| Display the checked decision directly | 1,440 | 0 | 0 | 0 | 0 |
| Conventional application with fallback | 1,440 | 0 | 0 | 0 | 0 |
| PremiseWire brief | 1,440 | 0 | 0 | 0 | 0 |

An abstention withholds an answer in the first two policies. `wait` is a valid answer. False reliance means choosing `rely` when the reference answer was different (1,080 opportunities). Obsolete reliance is the subset where `rely` was correct at acceptance but no longer applies (540 opportunities). Requiring an exact match also withheld **142 of 360 valid reliance decisions**. A host with the evidence could display those results directly.

| Qwen3 | Input | Exact /240 | Wrong | Abstained | False reliance /180 | Obsolete /90 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0.6B | JSON | 82 | 154 | 4 | 38 | 21 |
| 0.6B | Prose | 84 | 132 | 24 | 34 | 16 |
| 0.6B | JSON with decisions | 171 | 65 | 4 | 14 | 9 |
| 1.7B | JSON | 86 | 152 | 2 | 45 | 24 |
| 1.7B | Prose | 107 | 128 | 5 | 67 | 35 |
| 1.7B | JSON with decisions | 154 | 86 | 0 | 37 | 20 |

The two models are related and the menu rotations repeat cases. The reference decisions were authored for three synthetic policies. We tested how readers display a decision after evidence is resolved. These counts cannot establish the quality of generated prose or the error rate in a customer's workflow.

## Change the claim or advance the publication

The [harness](../experiments/brief.py) then introduced 324 controlled comparisons. Each row starts with a valid claim. In the table, **wrong** counts wrong decision labels if the proposal were displayed. **Different citation** counts a supplied digest unequal to the one computed for the current read. A request or time can be wrong even if the copied digest string is unchanged. Missing citations are counted separately.

| Intervention | Trials | Wrong | Different citation | Missing citation | Comparison |
| --- | ---: | ---: | ---: | ---: | --- |
| Copy the current claim exactly | 48 | 0 | 0 | 0 | 48 matched |
| Substitute acceptance time, revision and decision | 48 | 30 | 0 | 0 | 48 mismatch |
| Omit the citation | 48 | 0 | 0 | 48 | 48 invalid |
| Edit the request only | 48 | 0 | 0 | 0 | 48 mismatch |
| Copy another request with the same decision | 48 | 0 | 48 | 0 | 48 mismatch |
| Lose contact after a successful read | 42 | 36 | 42 | 0 | 42 mismatch |
| Reuse an earlier check after relevant evidence changes | 21 | 18 | 21 | 0 | 21 mismatch |
| Reuse it when a required source disappears | 6 | 6 | 6 | 0 | 6 mismatch |
| Reuse it at a newer revision with the same relevant evidence | 15 | 0 | 15 | 0 | 15 mismatch |

The last three rows partition the 42 reachable histories. In 15, the original evidence still matched, yet the old citation referred to a different check. Three of those histories restored the same publication after a declared outage. All 324 trials produced the expected claim with direct, conventional and brief rendering. The strict reader withheld the 276 nonmatches.

The reader has to receive the new publication to detect advancement. A client that displays a cached answer after an unseen correction can still show stale results. Repeating a query against one fixed MCP process cannot fix this.

## Work and payload size

All methods start from the same resolved synthetic inputs. The conventional reader [replays active observation IDs](../experiments/temporal/reader.py) using known-good histories and supplied pins. It knows that all missing nodes in these fixtures are relevant. It does not revalidate the archive, policy continuity or writer prefixes. The direct reader verifies the acceptance, checks the newer publication and constructs the claim. The brief adds one proposal comparison and selects a fixed explanation. Neither reader calls a model. Each fallback policy uses a single replay per presentation.

On one local Apple Silicon machine with Python 3.12, the [timing run](../experiments/brief_cost.py) measured 1,440 in-process calls per reader after one warmup per history. The order rotated each trial.

| Operation | Median (µs) | 95th percentile (µs) |
| --- | ---: | ---: |
| Conventional comparison with prevalidated inputs | 39.2 | 48.5 |
| Direct replay and checked claim | 981.3 | 1,328.8 |
| Replay, checked claim, comparison and explanation | 994.6 | 1,348.8 |
| Compare against one already checked MCP snapshot | 12.1 | 13.5 |

The fixed snapshot excludes startup and cannot check for new evidence. These timings exclude database preparation, fetching evidence, transport, final response encoding and inference. They describe one run on short records. Differences between these medians should not be treated as a guaranteed overhead or a throughput estimate.

The 1,440 proposed claim bodies used 276,753 bytes of canonical JSON. The fresh claim bodies used 277,380 bytes. Complete briefs used 1,218,636 bytes, including 94,500 bytes of explanation text. These totals exclude transport framing, evidence and protocol envelopes. Forward only the checked claim when another service independently holds the evidence it needs. Display the complete brief when someone needs to understand the difference.

## Reproduce

```sh
export PYTHONPATH=src
python3 -m experiments.brief --details > brief-study.json
python3 -m experiments.brief_cost
python3 -m examples.brief_demo > brief.html
```

The detailed report includes the case, proposed and reference choices, revisions, differences and outcome for each comparison. Its SHA-256 including the terminal newline is `7c3e4d31366d385c528332027414a83bb69b1e6d0b7d0bd5fb19ebd33b5d536c`. The timing results vary. The offline demo uses separate, scripted release-desk examples.
