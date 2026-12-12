# Does the interpreter improve release accuracy?

**Both checkers returned the same result in all 404 comparisons**, including 188 invalid answers. A short Python function written for this release policy matched PremiseWire's perfect scores when the host supplied the operation.

Run the comparison from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 -m experiments.paired
```

The [script](paired.py) reuses the archived predictions in [initial.json](initial.json) and [paraphrases.json](paraphrases.json). It runs offline without a model. It rebuilds the 101 histories for each wording and prediction method, then feeds identical writer and label sequences to two checkers.

- PremiseWire builds events, exchanges packets and evaluates the [release rules](../src/premisewire/samples/release.pw).
- A Python dictionary tracks each writer's active reports. A withdrawal removes that writer's previous report. Disputed tests cannot settle the decision. A definite rejection or unsigned build still blocks release.

The [trial's truth table](local_trial.py) scores both verdicts after the checkers return. Invalid answers count as incorrect. The JSON output lists any disagreement with the case pattern, withdrawing writer, expected answer and both verdicts.

| Wording | Prediction method | PremiseWire correct | Dictionary correct | Invalid per checker | False releases per checker |
| --- | --- | ---: | ---: | ---: | ---: |
| Initial | Model predicts operation and polarity | 8/101 | 8/101 | 93 | 0 |
| Reworded | Model predicts operation and polarity | 6/101 | 6/101 | 95 | 0 |
| Initial | Host supplies operation | 101/101 | 101/101 | 0 | 0 |
| Reworded | Host supplies operation | 101/101 | 101/101 | 0 | 0 |

The first method often predicts a withdrawal before the writer has asserted anything. Both checkers reject those inputs. With host-supplied operations, the model classifies only eight distinct statements per wording. The same predictions recur across many cases. These 404 pairs are correlated.

This control finds **no accuracy advantage** for the interpreter on this policy. It offers no evidence that the model learned to reason better. The dictionary handles only this fixed policy and the trial's short histories. The comparison leaves open whether a reusable policy, correction history and portable receipts save teams work across applications.
