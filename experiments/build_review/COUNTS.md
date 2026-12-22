# Counting a build history without enumerating it

The [first comparison](PLAN.md) exposed an avoidable limit. Five jobs can
produce 541 schedules, more than the general reader's bound of 256.
This separate check was designed after seeing the comparison with the local
script. The new calculation is specific to one GitHub Actions attempt with
the same job identities and immutable completed results at both desks.

## Why the count is exact

All selected jobs start without decisive evidence. A success, failure or
timeout adds exactly one fact. A job cannot retract or change that fact.
An observed failure rules out a later all-pass answer. An all-pass answer
requires every selected job to have finished successfully. The only possible
verdict change is therefore from unknown to the closing value. Comparing
closing values suffices for the **verdict** history under these assumptions.

Evidence preserves the individual job identities. Each batch of newly
decisive jobs at a snapshot can appear in any ordered grouping. With k
existing groups, the next job can join any of k groups or form one of k+1
new positions. Removing that job recovers the unique preceding grouping.
Multiply the counts across batches. A recorded commit has a single grouping.

For the same evidence history, both desks must finish with the same facts.
For every pair of results, one desk cannot require the opposite order from
the other. A known tie at one desk cannot be split at the other. With no
such contradiction, sorting the jobs by their two batch numbers respects
both orders. If either history is fully recorded, only its exact sequence
can match. Otherwise count the possible groupings within each set of jobs
tied on **both** desks. The largest result is 5,315,654,681,981,355 for
16 distinct jobs in a single missing interval. This fits a JavaScript safe
integer. No schedule list of that size is constructed.

## Independent check

Freeze a five-job synthetic attempt with one failure and four successes.
Give each job either no observation yet or one of five possible save
numbers. Keep contiguous nonempty saves numbered from one. This includes
the empty history and every intermediate closing subset. For each history
test both publication modes. For the empty history repeat the opening poll.

The [checker](check_counts.py) finds every full sequence compatible with
each desk by testing subsequences directly. Compare the complete product
of desk choices against the Python counting function. Separately pair each
desk with one partner ending on the same set, using a fixed permutation
within each closing subset. Recompute and verify the entire packet with
the public Python and Node.js readers on those pairs. The large Cartesian
product tests a counting function. The pairs reuse the same job outcomes.

## Results

All 2,164 desk configurations gave **4,682,896 ordered pairs**. The
Python function agreed with the exhaustive reference on both verdicts
and evidence, including all three counts. There were 2,060 definite
evidence matches, 4,644,788 differences and 36,048 ambiguous comparisons.
Many differences simply reflect different terminal job subsets.
The counts do not represent a customer workload.

The 2,164 end-to-end reports matched in both readers. The SHA-256 of
their canonical bytes in order with one LF after each packet was
`c38f177dfbc7adf695106585df969032bbf070737e860832539bee8ed1b20576`.
Run from the checkout with Node.js 22 or later.

```sh
PYTHONPATH=src python3 -m experiments.build_review.check_counts
```
