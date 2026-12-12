# When one correction reaches two reviewers

A build assistant withdraws its passing result. The QA assistant still has a passing lab report. The release assistant has a signature but needs the build result too. A coordinator reads both recommendations. Which earlier decisions need a second look?

| Decision | Earlier | Later | Why revisit it? |
| --- | --- | --- | --- |
| Build | Supported | Unknown | The only pass was withdrawn. |
| QA | Supported | Supported | The lab still supports QA. The earlier receipt also cited the build. |
| Release | Supported | Unknown | A signature alone cannot establish readiness. |
| Coordinator | Supported | Unknown | Both reviewers cited the same build. Trace the withdrawal once. |
| Documentation | Supported | Supported | No review needed. Its evidence is independent. |

A reviewer looking only at verdict changes would miss QA. Rechecking the whole team would bring in Documentation unnecessarily. PremiseWire and a simple queue keyed by active observations both identified the same four decisions.

## All five agents available

The [offline study](../experiments/network.py) compared **168 pairs of histories**, each starting with five supported decisions. Full replay identified 476 changed verdicts, 136 decisions that remained supported on changed evidence and 228 current decisions. Twenty of the 136 stale receipts belonged to the coordinator.

| Strategy | Decisions flagged out of 840 | Missed stale receipts | Unnecessary flags |
| --- | ---: | ---: | ---: |
| Review everyone | 840 | 0 | 228 |
| Flag changed verdicts | 476 | 136 | 0 |
| Follow every new event to downstream readers | 708 | 0 | 96 |
| Follow changed active observation IDs | 612 | 0 | 0 |
| PremiseWire | 612 | 0 | 0 |

The rule for this study was to renew any receipt whose active evidence had changed anywhere along a dependency path, including alternative ways of reaching the same answer. A stale receipt can still carry a correct recommendation. A team interested only in changed conclusions could use the second strategy.

Each combination of these histories appeared once.

- **Build** kept its original pass, added an unrelated note, added and then withdrew a contrary result, replaced the pass with a new pass, withdrew it, replaced it with a failure, or kept both a pass and a failure.
- **QA** had independent lab support throughout, gained it, lost it or had none throughout. A supported build or lab pass supports QA. A refuted build supplies contrary evidence. If both signs apply, the QA decision is disputed.
- **Release** kept its signature, withdrew it or replaced it with an explicit negative report. A supported build and a signature are both necessary. A refuted build or an explicit negative signature report refutes readiness.
- **Coordinator** needs both QA and Release. A refutation from either is enough to reject readiness. An unknown or disputed input satisfies neither sign of a rule.
- **Documentation** kept or withdrew its independent publication record.

The 7 × 4 × 3 × 2 combinations include two identical replays and four further pairs with no need for review. In those four pairs the build added an unrelated note or resolved a dispute by retiring the new contrary report. Both actions changed the history while leaving the original active evidence intact. This test compares endpoints. It cannot identify an action taken during the intervening dispute.

## When an upstream agent is unavailable

In a separate 192 pairs, one or more agents could supply no fresh snapshot. We retained their last observed histories and explicitly marked them unavailable. The other agents still received updates. A missing source blocks its own decision and every dependent decision, even with independent corroboration. This is stricter than an available source reporting an unknown result.

| Unavailable | Pairs | Blocked decisions per pair | Total blocked |
| --- | ---: | ---: | ---: |
| Build | 24 | 4 | 96 |
| QA | 84 | 2 | 168 |
| Release | 56 | 2 | 112 |
| QA and Release | 28 | 3 | 84 |
| **Total** | **192** | | **460** |

All strategies flagged every blocked decision. Of the other 500 decisions, 252 changed verdict, 56 required renewal and 192 remained current. The verdict reader missed those 56 renewals. Following every event added 64 unnecessary reviews. The active-ID queue and PremiseWire each flagged exactly 768 decisions, including all 460 blocked cases. No method had to infer an outage from silence.

## How the comparison works

The answer key replays assertions and withdrawals in ordinary Python, computes the five decisions with explicit truth tables and compares active evidence for a fixed set of ancestors per decision. It checks the interpreter's earlier and later verdicts, receipt equality, direct dependencies affected, distinct originating changes, missing inputs and review list. The [tests](../tests/test_network_study.py) include a deliberately double-counted origin at the coordinator.

The two queue strategies use a separate map from each agent to its immediate readers. One starts with every changed log. The stronger queue compares sets of live, relevant event numbers for each writer. This works here because each agent has at most one local writer, earlier events are immutable and the comparison knows which observations matter. Both queues visit each downstream reader at most once. The verdict strategy receives both full verdict lists and flags any missing result too.

The counts measure decisions flagged for review. They do not measure computation saved, human time or real error rates. PremiseWire evaluated both snapshots in every case. A small custom queue matched its review list on this fixed workflow. A pilot still needs to measure whether sharing receipts and correction histories across independently implemented agents saves review work.

## Do the explanations agree with replay?

Across the two panels, [a separate test](../tests/test_network_explanations.py) substituted every subset of changed local inputs for each available decision. One build substitution affected both reviewers in the same trial. The test checked 2,700 combinations for 1,340 available decisions. All minimum groups matched. Among 728 changed verdicts, 32 needed two input changes together and 60 had tied alternatives. The other 612 available verdicts stayed the same and returned no groups. The engine refused to explain all 460 blocked decisions.

[Try a six-agent example](network.md) that also includes a support assistant downstream of Documentation. The example uses a different QA rule and a replacement failure in place of a withdrawal alone.

## Reproduce

Run from the repository root with Python 3.11 or later. The experiment needs no model, customer data or network service.

```sh
PYTHONPATH=src python3 -m experiments.network
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_network*.py'
```
