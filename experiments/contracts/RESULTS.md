# Can two services keep different policy engines?

**Yes, for these release rules.** Node.js evaluating Wire and Python running Open Policy Agent (OPA) agreed on 144 current deliveries in each direction. They rejected 30 mismatches in each direction. In six of those, an older Wire policy and a newer Rego policy had been approved as a pair even though they disagreed. The [rollout check](../../docs/review-contract.md) caught the discrepancy before a real history was needed.

The application with Rego at both ends did just as well as the Wire queue on ordinary evidence changes. If both teams already use one engine, keep a single rule source. The mixed approach is useful for testing a migration or linking teams that must keep separate implementations. This experiment did not measure developer time saved.

## What the handoff test covers

We used [72 synthetic held-out histories](../interval/RESULTS.md), including recovered failures, missing job observations and outages. The [three methods](./__init__.py) start from the same job captures, passing checkpoint, current digest, reviewer, grant, permission epoch and intended rule revision. A host selects the applicable program for each endpoint. All three verify their own history and send only a 32-byte receipt. They use separate formats.

| Path | Sender and receiver | What a match covers |
| --- | --- | --- |
| [Application](application.py) | Rego twice | The application rebuilds the captures and opening with the common collector, reads jobs directly, pins Rego and compares a digest over the host record and four answers. |
| [Wire queue](../../docs/policy-queue.md) | Wire twice | The existing queue binds the interval, Wire policy, ordered goals, statuses and fired rule IDs. |
| [Contract](../../docs/review-contract.md) | Wire then Rego | Each verifies the complete interval and binds both policy pins, opening, ordered goals and statuses. Local rule names may differ. |

All three run the same local, serialized check at use. The host reads an approval before verification, then under one lock compares it to the live record and appends the result only if they still match. A scripted change after verification but before that operation exposes the risk of relying on the earlier check. A separate [threaded test](../../tests/test_contract_study.py) restores permission at a new epoch. The host protects only this local append. No remote display or external action was exercised.

## Outcomes

| Delivery schedule | Count per method | Application | Queue | Contract |
| --- | ---: | --- | --- | --- |
| Current history under each of two rule versions | 144 | Checked | Checked | Checked |
| Later attempts with identical answers | 6 | Rejected | Rejected | Rejected |
| Different rule and different answer | 6 | Rejected | Rejected | Rejected |
| Earlier rule delivered after accepting a replacement with the same answers | 6 | Rejected | Rejected | Rejected |
| History unavailable at recipient | 6 | Unavailable | Unavailable | Unavailable |
| Withdrawal during verification | 6 | Denied | Denied | Denied |
| Withdrawal before use | 6 | Denied at use | Denied at use | Denied at use |
| Restored permission at a higher epoch | 6 | Rejected | Rejected | Rejected |
| Older Wire and newer Rego approved together | 6 | Checked | Checked | Rejected |

The 48 changes reuse six uninterrupted and six recovered histories. Most vary one condition at a time. A rule substitution holds the epoch fixed to test the policy binding alone. Hosts should still advance it on real changes. The six mixed approvals compare the older Wire rule against itself in the queue and the newer Rego rule against itself in the application. Both are locally consistent. Their answers differ on `review.required`. Only the mixed handoff compares across the two rules. An application could implement the same comparison.

All 144 aligned reports were available under each method. Without the final host check, six obsolete results per method were ready for display. With it, no stale results were recorded. That figure counts stale evidence or authority separately from disagreements between approved implementations. An unavailable history is a missing input. An observed outage inside an available history can instead produce a valid `unknown`.

[Two-way verification](peers.py) separately sent 174 deliveries in **each** direction between a Node process evaluating Wire and Python invoking OPA. It includes the 144 aligned and 30 mismatched deliveries. It skips the missing-history and two active withdrawal schedules. Every matched answer set also agreed with the independent expectations from the job labels.

## Why preflight matters

The 72 job histories produce only eight distinct triples of current verdict, continuity and citation. The two matched revisions each reproduced 108 of 108 individual answers across all 27 synthetic triples. Each mismatched pair still agreed on **18 of 27** triples and 99 of 108 answers. The first difference appears on a build that passes throughout with new evidence. Only `review.required` changes. Some triples are synthetic edge cases that may never occur on a real feed.

The rollout changed 33 of 72 review decisions, with 24 refutations and nine unknowns becoming supported. The other three goals did not change. Both the [Rego revision](../../integrations/opa/release_v2.rego) and the [Wire revision](../../examples/policies/release_v2.pw) install the new condition without engine or application code changes. One change replaced a Rego line. The other replaced one Wire line with two. A two-engine rollout must maintain both files and approve the updated pair. A team using one engine changes just one policy.

## Local work and traffic

| Path | Receipt bytes | Policy calls | OPA processes | Median per aligned handoff |
| --- | ---: | ---: | ---: | ---: |
| Application + Rego | 6,144 | 378 | 378 | 22.154 ms |
| Wire queue | 6,144 | 378 | 0 | 1.440 ms |
| Wire to Rego | 6,144 | 378 | 186 | 11.667 ms |

Each row covers 192 senders and 186 receivers with available evidence. Receipt bytes exclude authentication, transport headers, the host's approvals, policy distribution and previously supplied histories. The two Wire versions are 477 and 550 bytes. The Rego files are 596 and 637 bytes. Version two of the mixed approach therefore needs 1,187 bytes of rule source across its two endpoints before the first receipt.

A local run on an Apple M5 used Python 3.12.13 and OPA v1.23.3. The table uses in-process Python for the service wrappers, rotating method order. Each timing covers issuance through verification on the 144 aligned handoffs, including local reads, evidence validation, digest work and process startup plus temporary policy file creation for each Rego invocation. It excludes fixture setup and the final host action. The separate Node experiment is untimed. **These numbers cannot rank engine throughput.** A long-lived OPA deployment avoids this command-line startup pattern. No network latencies or customer traces were measured.

## Reproduce

Python 3.11+ and Node.js 22+ suffice for the deterministic comparison. It uses a fixture in place of the Rego evaluator and omits timings. No OPA binary is included.

```sh
export PYTHONPATH=src
python3 -m experiments.contracts --details
python3 -m experiments.contracts.peers
```

The detailed fixture output including the final LF has SHA-256 `d81722dfbd5c8ee9bb40d17482589d3c25f506747cbb38fa35f5e2e9c57a6d1b`. For the actual Rego run, set `opa` to the absolute path of a [trusted OPA v1 executable](../../integrations/opa/README.md#reproduce-locally) and run the following in the same shell.

```sh
folder="$(mktemp -d)"
python3 -m integrations.opa.conformance "$opa"
python3 -m experiments.contracts.peers --opa "$opa"
python3 -m experiments.contracts --opa "$opa" --details > "$folder/measured.json"
python3 -m examples.contract_demo "$folder/measured.json" > "$folder/replay.html"
printf '%s\n' "$folder/replay.html"
```

The conformance command compares the checked-in examples against a fixed application table. Use [preflight](../../docs/review-contract.md#check-a-proposed-pair-before-rollout) to test a candidate approved pair directly. A passing result describes the supplied inputs and this execution only.
