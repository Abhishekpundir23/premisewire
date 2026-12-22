# Which job records should a reviewer look up?

Three jobs passed. The left worker kept only the opening and closing
snapshots. The right worker also kept a snapshot with jobs 1 and 2
passing while job 3 was still queued. Both workers know the final answer.

Asking the left worker about jobs 1 and 2 leaves the evidence comparison
open however it answers. The right worker's snapshots allow either order
or a single save for those jobs. Ask instead about **jobs 2 and 3**.
The right worker already saw job 2 before job 3.

| Left worker's original record | Possible left histories | Shared with the right | Evidence comparison |
| --- | ---: | ---: | --- |
| Job 2 before job 3 | 5 | 3 | Uncertain |
| Both in one save | 3 | 0 | Different |
| Job 3 before job 2 | 5 | 0 | Different |

In the first row, both workers could have saved jobs 1 and 2 together
and then job 3. The left worker could also have saved job 2, then job 3,
then job 1. The right worker's intermediate snapshot rules that out.
The rows describe conditional outcomes. If the original record is
unavailable, the comparison stays uncertain.

## Planned comparison

The [plan](PLAN.md) fixed 1,024 pairs. On **593** pairs the histories
definitely differed. The first witness was a result missing at one worker
in 6 cases, opposite orders in 326 and an incompatible recorded tie in
261. Another 132 pairs definitely matched. The remaining **299** were
ambiguous, giving 897 possible answer categories for one question.

The product chooses neighboring jobs from an order compatible with both
workers, preferring a pair whose relation one worker knows. The baseline
takes the first unresolved pair in job index order. For each method we
count answers that would settle the evidence comparison. Each question
has three possible answers. We also count cases in which **every** answer
would settle it.

| Synthetic sample | Pairs | Ambiguous | Answers settling it, product | Answers settling it, first pair | Cases guaranteed, each method |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous matrix | 256 | 90 | 208 | 200 | 48 |
| Previous controls | 17 | 5 | 10 | 8 | 0 |
| All paired three-job views | 676 | 129 | 304 | 296 | 60 |
| Four recorded jobs against endpoints | 75 | 75 | 150 | 150 | 0 |
| Total | 1,024 | 299 | 672 | 654 | 108 |

The chosen question covered more answers in 9 cases. The other 290 tied.
**Both methods guaranteed a decision in 108 cases.** In all 75 four-job
comparisons the first worker had one fully recorded history. A contrary
answer from the second worker would rule out that history. A compatible
answer would still leave more than one possible order. In that sample,
every question therefore resolves exactly two of its three branches.

## What if we give the baseline the same useful clue?

This additional check followed the planned comparison. Some of the cases
repeat. Counting each trusted context digest once, including both modes
and the ordered capture fingerprints, leaves 956 distinct contexts and
267 ambiguous comparisons. We added a simpler selection rule. Scan pairs
in job index order and take the first pair known at just one worker.
If none exists, take the first unresolved pair.

| Method on distinct contexts | Answers resolving the comparison out of 801 | Cases guaranteed out of 267 |
| --- | ---: | ---: |
| First unresolved pair | 588 | 96 |
| First pair favoring a known relation | 602 | 96 |
| Product question | 602 | 96 |

Seven distinct contexts accounted for the gain over the first unresolved
pair. The stronger baseline and product tied on every context. Both reached
the largest number of settling answers available from one pair at one
worker in each example. We checked every candidate through six jobs.
In the 16-job control every pair is equivalent by symmetry.

This result supports looking for a relation the other worker knows.
It gives no reason to prefer the product for question selection alone.
We counted each answer category once, even when different numbers of
histories support those answers. Nothing here estimates the frequency
of particular answers, availability of archives, cost of another lookup
or time saved in a real investigation.

## Reproduce

From the project root with Python 3.11 or newer and Node.js 22 or newer,
run the following command. No model, network or saved private logs are
needed.

```sh
PYTHONPATH=src python3 -m experiments.build_explanation
```

The [reference](reference.py) enumerates complete ordered batches of
decisive job results. Every observed snapshot must occur as a prefix.
When a worker recorded each actual save, exactly those prefixes must
occur. Intersecting the two sets checks each reported reason or matching
example. The alternative must fit the questioned worker and give a
different answer to the question. Filtering the worker's set by each
possible answer checks every remaining count. The 16-job control uses
a recurrence on which of two specified jobs appear in the first batch.
A [separate test](../../tests/test_build_explanation_study.py) compares
that recurrence with explicit orders on two through six jobs.

Python and [Node.js](peer.mjs) produced and verified all 1,024 packets.
Each reader rejected all 4,096 alterations. Python 3.11 through 3.14
with Node.js 22 and 26 reproduced the same study output. The canonical
packets totaled 382,645 bytes excluding captures, trusted contexts
and framing. The SHA-256 of the packets in fixture order, with one
LF appended to each for hashing, was
`7e9f7439345e20dd150883f9afb0cbb9ea56fb0aec216aaa81e2c64e3f6fbfc0`.
