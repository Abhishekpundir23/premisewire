# Which delayed recommendations need another look?

When an older answer arrives after a newer one, the two may suggest exactly the same step. In a five-agent simulation, checking only the step missed **93 of 240 stale replies**. Rejecting every changed snapshot sent **185 of 210 still-current replies** for an unnecessary recheck. PremiseWire and an independent queue tracking active observation IDs found the same 240 stale replies.

## Main comparison

[The experiment](../experiments/late.py) delivered two responses in reverse order for each of five targets across 90 pairs of histories. The table counts only the older 450 replies. A positive reply is one supported when issued. Stale means the active evidence changed somewhere on a path to its goal, even when its verdict survived.

| Recheck policy | Flagged / 450 | Stale missed / 240 | Stale positives missed / 120 | Unnecessary / 210 current |
| --- | ---: | ---: | ---: | ---: |
| Any change to the network snapshot | 425 | 0 | 0 | 185 |
| Different suggested review step | 147 | 93 | 36 | 0 |
| Independent queue of active observation IDs | 240 | 0 | 0 | 0 |
| PremiseWire delivery check | 240 | 0 | 0 | 0 |

All four policies detected all 58 cases in which a previously supported answer lost support. The 36 missed positive replies were still supported with **obsolete citations**. The remaining 57 action-only misses were 39 repeats of `pause` and 18 of `withdraw`. In four of those pauses the verdict changed between unknown and conflict. Overall, 115 stale replies preserved the same verdict.

The newer replies were current in all 450 controls. Substituting the newer request ID while verifying the older reply failed all 450 times, even for matching snapshots. These are checks of expected request identity. This experiment used the stateless verifier. The separate [local inbox experiment](inbox-results.md) tests recording a reply under concurrent updates.

## Missing sources and recovery

A separate panel used 100 requests, repeating the same replies under an outage and two possible recoveries. The host declared the missing nodes independently. All four policies held a reply if any required source was missing.

| Point in the exercise | Current | Blocked | Stale | Action-only misses | Unnecessary whole-snapshot rechecks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source unavailable | 50 | 50 | 0 | 0 | 50 |
| Source returns with the same records | 100 | 0 | 0 | 0 | 0 |
| Source returns with fresh affirmative evidence | 50 | 0 | 50 | 26 | 50 |

The active-ID queue and PremiseWire agreed with the reference on every row. Fresh affirmative reports changed the evidence even when the advice stayed the same. Those results depend on the host knowing which writers are unavailable.

## Design and limits

Every baseline supported all five recommendations. One build feeds QA and packaging, both feeding a coordinator. QA also has a device result. Documentation is a separate decision.

- The first build update either leaves the pass alone, withdraws it, replaces it with another pass, replaces it with a failure or disputes it.
- The next update leaves it alone, adds an unrelated note, adds then withdraws a contrary observation, or replaces all live reports with a pass, a failure or both.
- Three local variants leave both readers alone, remove QA's device check or replace the packaging signature. That gives 5 × 6 × 3 = 90 pairs. Five pairs have identical endpoints.
- The outage exercise crosses the five first edits with four missing sets and five targets. The missing sets are build, QA, QA plus packaging, and documentation.

Independent [truth tables and live observations](../experiments/network.py) supply expected states using each target's fixed ancestor set. [Tests](../tests/test_late_study.py) also replay the main panel with a separate recursive reader. The strong conventional comparator tracks changed event IDs and propagates them to dependent agents. It assumes immutable, validated prefixes and a known dependency map. A simple application that already has these can reproduce the same decisions.

The 450 canonical replies occupied 199,962 bytes without framing. Sending only the action, target and request would take 22,986 bytes. Counting all three input documents afresh per case gives 1,168,500 bytes of trusted source material. Receivers may keep those histories locally. The larger reply carries the exact evidence commitments. These counts establish neither bandwidth savings nor elapsed review time. The check still evaluates the full network. The potential benefit is a narrower list for a human or another process to revisit.

## Reproduce

```sh
PYTHONPATH=src python3 -m experiments.late
PYTHONPATH=src python3 examples/late_replies.py > late-replies.html
```

All records are synthetic. These counts describe repeated, related decisions under the stated policies. No model chose the steps. No result measures human error, customer demand or production savings.

[Use the reply protocol](reply.md) · [How a receiving model handled corrections](../experiments/receiver/RESULTS.md)
