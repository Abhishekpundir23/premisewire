# Evaluating a decision

PremiseWire answers two questions for a particular snapshot. Which statements does the policy support? Which unresolved observations could change the answer?

## Walk through a correction

Run this example from the repository root with the package installed. It uses the same [release policy](../src/premisewire/samples/release.pw) throughout.

```python
from pathlib import Path
from premisewire import evaluate, parse

policy, log = parse(Path("src/premisewire/samples/release.pw").read_text(encoding="utf-8"))
for n in range(3, len(log) + 1):
    result = evaluate(policy, log[:n], "release.ready")
    print(log[n - 1].id, result["status"], result["frontier"]["positive"])
```

| Last event | Decision | What changed |
| --- | --- | --- |
| `builder:1` | supported | All three release requirements have evidence. |
| `qa:1` | unknown | QA and CI disagree about `tests.pass`. Neither sign can satisfy a rule. |
| `qa:2` | supported | QA withdraws its own assertion. CI's assertion remains active. |
| `reviewer:2` | unknown | The reviewer withdraws approval. There is no evidence against approval yet. |
| `reviewer:3` | refuted | An explicit `!review.clear` activates the rejection rule. |

After event four, the conflict belongs to `tests.pass`. The release itself is unknown because no rule establishes either release outcome. This distinction tells a receiving agent where to investigate.

## State and provenance

Query a declared atom without a leading `!`. Each input atom has two independent sets of active assertion IDs, one for each sign. Retraction removes only its target from those sets. An assertion counts once regardless of repetition in the transport. An agent may issue distinct assertions for the same observation, and each has its own ID.

| Positive support | Negative support | Status | Satisfies |
| --- | --- | --- | --- |
| Empty | Empty | `unknown` | Neither sign |
| Present | Empty | `supported` | `a` |
| Empty | Present | `refuted` | `!a` |
| Present | Present | `conflict` | Neither sign |

For derived atoms, fired rule IDs take the place of assertion IDs. Every literal in a rule body must match. Multiple rules for one sign provide alternatives. The engine evaluates the acyclic graph in dependency order and settles both signs of each atom before evaluating its dependents. It makes no inference from a missing fact. An independent proof can still succeed when a different path encounters a conflict.

The public Python entry point `premisewire.evaluate(policy, events, goal)` validates history and returns a JSON-compatible dictionary. The internal kernel assumes validated input.

- `status` gives the result for `goal`. `nodes` includes every atom and its direct `positive` and `negative` support IDs.
- Find a fired ID in `rules` and follow its `body` recursively to reach source events. The `blocked_by` list identifies every unmet literal, including the sign it needed. Check the atom's status to distinguish missing evidence, disagreement and contrary evidence.
- `retracted` lists retired assertion IDs. Look up the corresponding retraction events in the log for reasons. All ID lists use lexicographic order. Ordering carries no weight.
- `frontier` and `frontier_truncated` describe hypothetical resolutions for each sign of the goal.

## Reading the frontier

At event four in the release example the result includes

```json
{
  "frontier": {
    "positive": [["tests.pass"]],
    "negative": [["!tests.pass"]]
  },
  "frontier_truncated": {"positive": false, "negative": false}
}
```

Each inner list is one set of input states sufficient to obtain the requested result. The outer list offers alternatives. A plan such as `["a", "!b"]` asks what would happen if `a` became supported and `b` became refuted together. All other inputs keep their current states. Only unknown and conflicted inputs may change in this analysis. Resolving a conflict means removing **all** opposite support, which may require several writers to correct their records.

| Value for one sign | Interpretation |
| --- | --- |
| `[[]]` | Already established. Zero changes suffice. |
| `[]` with truncation false | No permitted input resolution achieves this outcome. A correction to settled evidence could still change it. |
| `[]` with truncation true | No plan found within budget. Reachability is undecided. |
| Nonempty plans | Each listed plan produces that exact outcome when the engine evaluates it. |

These are counterfactuals. They do not modify evidence or authorize action. They tell an investigator which questions could matter. A plan says nothing about the likelihood, truth or cost of a resolution. Future observations can invalidate a conclusion, including by introducing a conflict that disables an earlier proof. Evaluate again after each handoff.

## Bounded search

The forward verdict and its support are exact under these rules. Only the frontier search has an approximation budget.

The solver tracks separate conditions for each rule firing and failing. Each condition is a disjunction of cases. A case specifies required and forbidden input resolutions. Conjunction joins compatible cases. Disjunction drops redundant cases. To establish a sign, a matching proof must fire and every opposing proof must fail. This last check matters when one observation affects multiple paths. Every returned plan is replayed through the forward evaluator.

Search retains at most 64 cases per intermediate condition and considers at most 65,536 case pairs per evaluation. Case order and rule order are deterministic. For a side with `frontier_truncated` false, the answer contains all inclusion-minimal sets. No proper subset of a listed plan achieves the same outcome. When the flag is true, plans are minimal among retained candidates only. A smaller plan or another alternative may have been missed. Plans sort by size and then lexicographically.

The [engine tests](../tests/test_engine.py) compare the solver with exhaustive assignment enumeration on 100 seeded small graphs, exercise contradictory paths and explicitly check budget exhaustion.

## Single-withdrawal impact

A frontier answers what additional information could settle a question. Impact asks a separate question. If exactly one existing observation disappeared, which withdrawals would change the decision?

```sh
premisewire example > review.pw
premisewire impact review.pw release.ready --step 4
```

The snapshot contains four active assertions. The two test reports disagree, leaving the release verdict unknown. The command reports two changes.

| Assertion withdrawn in isolation | New release verdict | Atoms whose states change |
| --- | --- | --- |
| `ci:1` | refuted | `release.ready`, `tests.pass` |
| `qa:1` | supported | `release.ready`, `tests.pass` |

No retractions are appended. A fresh run against the same inputs gives the same output. If a withdrawal changes only the provenance while the goal keeps the same four-state verdict, it is absent from `changes`. A [receipt](protocol.md#receipts-and-persistence) can still detect that difference.

The implementation allocates one bit for the observed state and one for each active assertion. In each alternate state, exactly the corresponding assertion is absent. For each sign the engine takes the union of contributing observations. Each rule evaluates all alternatives in parallel using integer bit operations. For a literal to participate in a proof, its own sign must be supported and its opposite absent in that same alternative. Taking the union of firing rules then determines the derived supports. Comparing the two sign masks with the observed state gives the exact changes in one traversal of the policy graph.

The calculation works at the event limit and is independent of the bounded frontier search. The [impact tests](../tests/test_impact.py) cross-check ordinary retraction and replay for all 64 assignments of three four-state inputs. It does not test simultaneous withdrawals, estimate which source is more reliable, or recommend discarding inconvenient evidence.
