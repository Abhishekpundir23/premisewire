# Can reviewers settle a disagreement when some saves are missing?

**A gap can be harmless on one question and decisive on another.** In the
[earlier 32 release reviews](../journal_comparison/RESULTS.md), a heartbeat
gap allowed a definite match on both questions. In another pair, the first
approvals had different evidence text. Both were withdrawn. No possible
grouping of the later replacement could erase the earlier evidence
difference. The verdict histories could still match or differ.

On these 32 pairs the new reader settled **one of six** previously uncertain
verdict comparisons and **two of five** evidence comparisons. For a failure
and its correction inside one gap, the failure could have appeared in an
earlier save or both could have been published together. The comparison
with an atomic save stayed uncertain.

## What exhaustive replay established

The [plan](PLAN.md) fixes three samples. The [reference](oracle.py) assigns
every record, including monitor traffic, to a valid save number, then
recomputes full active assertion sets and applies the checkout rules at
every save. It compares every pair of possible distinct sequences. Both
readers matched the reference whenever the projected schedules fit the
budget. **No definite claim contradicted any permitted completion**, even
on the six pairs above the limit.

All columns after “Initially uncertain” divide that count. A newly certain
difference may still require an investigation.

| Sample | History | Initially uncertain | Now same | Now different | Still ambiguous | Unresolved only by limit |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Prior 32 | Verdict | 6 | 1 | 0 | 5 | 0 |
| Prior 32 | Evidence | 5 | 1 | 1 | 3 | 0 |
| Matrix 1,764 | Verdict | 1,700 | 211 | 1,110 | 379 | 0 |
| Matrix 1,764 | Evidence | 1,700 | 211 | 1,110 | 379 | 0 |
| Controls 13 | Verdict | 12 | 5 | 1 | 2 | 4 |
| Controls 13 | Evidence | 11 | 2 | 2 | 7 | 0 |

The matrix crosses all 42 histories of a disputed passing test, a hold
and its withdrawal with all 42 histories of those same events at the
other desk. It includes all writer orders, ties and gap markings after
one fixed opening save. The four possible active sets after opening map
one to one to the four verdicts. This explains the identical counts on
the two axes. Many pairs share histories. These are checks on a small
state space under a single policy and cannot estimate field error rates
or savings in review time.

## What if every gap is treated as one save?

One atomic save is always a legal completion. The shortcut made zero
false matches and zero false alarms on questions with a unique answer.
On ambiguous questions it gave an unjustified definite answer every time.

| Sample | Verdict matches | Verdict differences | Evidence matches | Evidence differences |
| --- | ---: | ---: | ---: | ---: |
| Prior | 4 | 1 | 2 | 1 |
| Matrix | 99 | 280 | 99 | 280 |
| Controls | 1 | 1 | 6 | 1 |

## What the limit costs

* Seven holds and a monitor pulse with its withdrawal admitted 3,392 raw
  schedules. Removing monitor records left 64 schedules, 64 evidence
  sequences and just one verdict sequence.
* Nine holds in one gap allowed 256 schedules. Two gaps of five holds
  each also allowed 256. Both yielded a definite verdict match against a
  single commit. In the second case the evidence histories always differed
  because the first five holds had a known publication boundary.
* Ten holds in one gap allowed 512 schedules. Five records from four
  writers allowed 308. Both exceeded the ceiling of 256 per desk. Across
  six over-limit controls the readers preserved the original comparison.
  Exhaustive replay found four additional verdict matches that the limit
  withheld. It found no missed evidence resolutions.

## Verification and reproduction

Python and Node.js independently created and verified all 1,809 canonical
packets. These byte totals exclude the two journals required for checking.

| Sample | Original comparison bytes | Analysis bytes including comparison |
| --- | ---: | ---: |
| Prior | 36,514 | 43,530 |
| Matrix | 2,297,276 | 2,688,398 |
| Controls | 15,382 | 18,385 |

Run from the project root. Python 3.11 with Node.js 22 and Python 3.12
with Node.js 26 produced identical JSON. The [study](__main__.py) checks
the [input fingerprint](PLAN.md) before scoring, and stops on a mismatch.

```sh
PYTHONPATH=src python3 -m experiments.journal_gaps
```

The packet SHA-256, with one LF appended after each message for hashing,
is `6f8e8c81b247c1832f6a5a73c0010e8220a9bc1f61a66fcf916fd7f10e1ee492`.

## Comparison with Open Policy Agent

For a second implementation, [checkout.rego](checkout.rego) receives raw event
groups keyed by the journal pins and an ordered list of pairs. The host
chooses and checks the histories. Rego assigns save numbers, enforces writer
order, computes active assertions at every possible save and compares the
sets of change sequences. It receives no rules or computed answers from
PremiseWire. The application contains its own copy of the checkout rules.

On OPA 1.23.3 the verdict and evidence results **and all six sequence counts**
matched across the earlier 32 and the 1,764 matrix pairs. This is a tie on
1,796 pairs using 124 pinned histories. The application accepts at most four
events in gaps per desk across a whole history. We excluded the entire
controls sample, which tests larger cases and the reader limit. This check
does not measure deployment cost, speed or verification of incoming packets.

With a trusted OPA executable on the path, run the [comparison](opa.py).

```sh
PYTHONPATH=src python3 -m experiments.journal_gaps.opa opa
```

The SHA-256 of the canonical Rego results is
`3e7ac5d995734fd4e6f4f018668178e75c46e30cc6c86446da2c45a222a2e990`.
