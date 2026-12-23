# Choosing the second question

Suppose QA saw three jobs arrive between polls. Release saw jobs 1,
2 and 3 in three successive polls. QA confirms 1 came before 2. Five
QA histories remain. Only one matches release.

| QA saves in order, with brackets for a batch | 2 compared with 3 |
| --- | --- |
| [1] [2] [3] | before |
| [1] [2,3] | together |
| [1] [3] [2] | after |
| [1,3] [2] | after |
| [3] [1] [2] | after |

Ask QA about 2 and 3. Every complete reply settles the comparison.
Asking about 1 and 3 instead would leave the first three histories
possible after a `before` reply. Both questions would reveal one new
position. The [walkthrough](build-followup.md) shows an example where
the right question goes to the other desk.

## Inputs and scope

Start with a [checked first answer](build-answer.md) that reports
`before`, `together` or `after` and leaves evidence uncertain. The
planner uses only that relation and the pinned polls. It cannot base
the choice on new, unapproved records. It assumes the host will decide
whether to allow a lookup after seeing the recommendation.

Try every pair of decisive jobs first seen in the same interval at
a desk recording snapshots. Skip the original pair on the original
desk, in either orientation. All other pairs in such intervals can
still vary. With just one constraint, an unmentioned job may precede,
join or follow the batch of a mentioned job. Recorded commits already
determine the order of every pair on their desk.

## Count both relations together

Each desk admits a set of save orders. Matching histories belong to
the intersection. For each proposed answer, apply both constraints to
that intersection and each desk's own constraints to its individual set.

1. Group jobs by first decisive capture. For the intersection use the
   pair of capture indices, one per desk. The verified first answer
   leaves a common order possible, so these pairs have no inversions.
   Increasing lexicographic order respects both desks.
2. A comparison across groups has a fixed result. A commit also fixes
   every comparison inside its group to a tie. In the intersection
   either desk's recorded tie suffices. A conflicting answer gives
   zero orders.
3. Within each free group mark the jobs from comparisons that lie
   entirely inside it. There are at most four. Enumerate their ordered
   partitions by assigning contiguous ranks starting at zero. At most
   75 partitions of four jobs survive the rank check. Keep the
   partitions satisfying all the group's comparisons together.
4. For each remaining partition with `k` batches and `r` unmarked jobs,
   count extensions using the recurrence below. Sum within a group
   and multiply across groups. A group with no marked jobs has the
   usual [ordered partition count](../src/premisewire/build_review.py).

```text
E(k, 0) = 1
E(k, r) = k × E(k, r−1) + (k+1) × E(k+1, r−1)
```

Add the remaining labelled jobs in a fixed order. The next job can join
one of the existing batches or start a batch in one of the gaps,
including either end. Removing that job from the result uniquely
recovers the predecessor. Counting each relation separately and then
multiplying their fractions would miss the dependence shown in the table.

## Choose and verify

Each branch reports the two set sizes and their intersection size.
An empty intersection proves a difference. Two identical singleton sets
prove a match. All other branches remain uncertain. Rank questions by

1. most complete reply categories that settle the comparison,
2. largest sum of `left × right` over those settled branches,
3. fewest new (desk, job) positions,
4. lowest ascending job pair, then left before right.

The product counts pairs of compatible histories. Python integers and
Node.js BigInt keep the ranking exact even when that product exceeds
the safe wire integer range. No product goes on the wire. The
[study](../experiments/build_followup/RESULTS.md) shows why counts
of compatible histories make poor estimates of real incident rates.

The canonical `premisewire/build-followup/1` plan binds the first
answer by its SHA-256 digest. It includes the previous finding, number
of candidates, number of additional positions, selected question and
three outcomes. The `premisewire/build-followup-answer/1` reply binds
the plan and its independent second grant by their digests. A complete
reply selects the matching outcome. A missing position gives a null
answer and preserves the previous counts. Neither changes the verdict.

For one desk the archive and revision must match across records.
A repeated job must keep its original position. Known positions from
distinct capture intervals must increase in capture order. These checks
can reject inconsistent records. The rank calculation uses only the two
authorized relations and the polls, even when the host can infer more
from local numbers. Positions on different desks have no common clock.

Readers reconstruct the entire plan and verify the first record again
after the second read. A host must protect the input files and supply
current grants. These checks cannot give an atomic snapshot across
archives, detect an entire stale bundle, or turn a grant for a record
into permission to approve a release.
