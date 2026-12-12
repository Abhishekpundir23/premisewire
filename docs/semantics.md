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

The forward verdict and its support are exact under these rules. The frontier search and the large-case question planner each use a finite search budget.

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

## Choosing the next question

An agent can ask which **one** open observation to investigate next. This differs from pursuing the shortest proof of a desired verdict. The planner considers all four outcomes, including an unresolved result. An apparently supported decision may still have an open path to a conflict.

```sh
premisewire example delivery > delivery.pw
premisewire investigate delivery.pw delivery.verified --step 0
premisewire investigate delivery.pw delivery.verified --step 4 --unavailable depot.receipt
```

At step zero the planner chooses `direct.route`. No answer alone would establish delivery. The `witness` shows why the route matters. Assuming a depot receipt, an indirect route establishes delivery. A direct route would leave the result unknown because a transfer record is still missing.

| Replay step | Evidence on file | Result | Next question |
| --- | --- | --- | --- |
| 0 | None | Unknown | Was the route direct? |
| 1 | Indirect route | Unknown | Does the depot have a receipt? |
| 2 | Depot receipt confirmed | Supported | None |
| 3 | Depot withdrew the receipt | Unknown | Can the depot verify a replacement? |
| 4 | Vendor receipt, depot unavailable for this call | Unknown | Is the transfer recorded? |
| 5 | Transfer recorded | Supported | None |

The current history stays intact. This Python example runs against a selected snapshot from the [delivery sample](../src/premisewire/samples/delivery.pw).

```python
from pathlib import Path
from premisewire import investigate, parse

policy, history = parse(Path("delivery.pw").read_text(encoding="utf-8"))
plan = investigate(policy, history[:4], "delivery.verified", unavailable=["depot.receipt"])
assert plan["status"] == "unknown"
assert plan["question"]["atom"] == "transfer.logged"
assert plan["question"]["outcomes"]["supported"] == "supported"
```

### Interpreting the result

- `status` is the observed verdict. `snapshot` is the digest of the validated history. `hypothetical` marks the comparison. Recompute on new evidence.
- `question.atom` is an unknown or conflicted input reachable through the goal's rules. `sources` lists authorized writers. `positive` and `negative` contain their current assertion IDs. `withdrawals` lists those IDs whose removal in isolation would change the goal. There can be several opposing assertions, so both possible resolutions can matter even when no single withdrawal suffices.
- `outcomes` shows the immediate goal verdict if the input becomes supported, becomes refuted or stays unchanged. `witness.given` lists hypothetical changes to other inputs and `witness.outcomes` compares the three answers assuming those changes. An empty list means the answer already matters on its own.
- `stable: true` means all remaining combinations of answers leave the current four-state verdict unchanged. A goal can be stably unknown. `stable: false` comes with a distinguishing example. `stable: null` means search was inconclusive. When `question` is null, always check `stable` before stopping.
- `unavailable` is a per-call list of distinct unsigned input names held fixed for the current review. Add an input to this list if investigating it produced no conclusive answer. Pass the full list when asking again. Removing it makes the input eligible again. This has no effect on saved evidence or receipts.

A question concerns the state of one input. A missing fact may need a new signed assertion. A disputed input requires the owners of **all** active contrary assertions to withdraw them. An additional vote cannot settle it. The planner assumes that every eligible input can resolve either way or stay as it is. It holds already settled inputs fixed. It does not model new contradictions, unrelated corrections, elapsed time, writer availability, observation reliability or the remaining event capacity. Use normal validated observations for any update. A suggestion never authorizes a withdrawal.

### How the choice is made

**Exact mode** covers up to seven open inputs in the dependency graph after exclusions. For each input the planner models three equally weighted, independent answers. Each question costs one unit, even when several writers must investigate. There are at most 2,187 complete assignments. The engine evaluates all of them together using one bit per assignment for each signed literal.

Consider a set of assignments still consistent with the answers so far. If they all give the same verdict, stop. Otherwise try each unasked input. Charge one question for every assignment in the set and add the optimal costs of the three answer branches. Pick the smallest total. Memoization limits this search to at most 16,384 distinct subproblems. Ties favor disputes, then lexical order. Divide `cost.questions` by `cost.worlds` for the average under these assumptions. The witness uses the fewest other resolutions needed to demonstrate a difference for the selected question.

**Bounded mode** covers larger graphs. The planner reuses the frontier solver with the unavailable inputs fixed. It searches for a change in either sign of the goal's raw support, so a move from supported to conflict also counts. It chooses a shortest retained plan and replays it. Even if search was truncated, the initial and final verdicts differ. Repeatedly halving this sequence of changes isolates a single question with different outcomes in a specific context. A missing plan proves stability only when both sign searches are complete. The same limits of 64 cases per condition and 65,536 case pairs apply to this search. Bounded mode reports no optimal cost.

The [independent replay tests](../tests/test_investigate_oracle.py) compare every partial investigation in four small policies against exhaustive adaptive decision trees. See the [five-workflow comparison](questions-results.md) for the baseline results and their limits.
