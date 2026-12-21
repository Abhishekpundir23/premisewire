# What can a team already do with Open Policy Agent?

**The two implementations tied on the decision history.** We wrote a [Rego policy](brief_release.rego) for Open Policy Agent 1.23.3 and compared it with the PremiseWire brief. Both matched the [release application's own calculation](cases.py) on all nine fields in 576 synthetic cases. A team already using Rego with trusted records can calculate this result there.

| Histories | Rego matches | Brief matches | Recoveries | Evidence only | Uncertain | Changed | Steady |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 24/24 | 24/24 | 8 | 4 | 4 | 4 | 4 |
| Regrouped | 552/552 | 552/552 | 304 | 60 | 188 | 0 | 0 |

## What each implementation received

This is an additional deterministic comparison after the [model study](RESULTS.md). Each method starts from the same trusted records and publication boundaries. The [runner](opa.py) gives Rego the desk name, opening events and following groups with event IDs, kinds and claim values. Rego computes active evidence at each save, matches withdrawals to assertions and evaluates the release rules. The policy gets no verdicts, selected citations, reference answers or scenario labels.

PremiseWire builds and locally verifies a brief using the journal and its trusted pins. We compare the opening and closing verdicts, outcome, number of steps, gap positions, first change, first and last verdict changes and the selected changes with their citations. The three programs have to agree on all nine fields, including every selected ID and its ordering.

The second set starts with the four histories in which an approval changed before a failure and recovery. For each, the runner merges adjacent saves in every possible combination, then marks either no gap or one group as a gap. It excludes histories from the first set and checks for duplicates. These 552 variations reuse four sets of records. All have matching opening and closing verdicts. They emphasize grouping and do not estimate how often these cases occur.

## Where the result stops

The Rego policy is specific to these desks. It assumes a complete opening, validated withdrawals and exactly one verdict at each observed endpoint. There are no measurements of speed, deployment cost, work to maintain the rules, origin authentication or live integrations. The comparison excludes receipt digests and the handoff itself. The [two-reader study](RESULTS.md) separately tests a Python and Node.js exchange. A potential customer would need to value that exchange enough to justify relying on another component.

## Repeat locally

Use an installed copy of PremiseWire from this checkout and set `OPA` to the absolute path of a trusted [OPA 1.23.3 executable](../../integrations/opa/README.md). Run from the checkout root with assertions enabled.

```sh
"$OPA" check --strict experiments/journal_brief/brief_release.rego
python -m experiments.journal_brief.opa "$OPA"
```

The runner checks the OPA version, refuses missing results and stops on any disagreement. The digests of the canonical input and output pairs are `aa4d09a1b025dd7c99c8b0a78cbdc876b4142186f4e4cbdfd394251775c9012f` for the original cases and `a9e21b473734e55cb982169033913aaebd9d5c02aec81a15eb171a5810beb0d2` for the additional cases.
