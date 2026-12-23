# When does a second question settle the comparison?

Reuse the [frozen sample](../build_explanation/cases.py) in its original
order and check its digest. Take only the three complete records per
question from the [first answer study](../build_answer/RESULTS.md).
Keep every case where the comparison is still uncertain, including
repeats. Expect 225 such combinations of input and first relation.
Also report results counting each (trusted context, first relation) once.

## Count possible histories independently

For up to six decisive jobs, [enumerate](../build_explanation/reference.py)
all orders with ties consistent with the captures and recording mode
at each desk. Filter the answering desk by the first relation. Try every
ascending job pair at either desk whose relation still varies. Filter that
desk's remaining orders again for each possible second relation. The
intersection counts equal histories and the product of set sizes counts
all ordered pairs of histories. A zero intersection proves a difference.
Two identical singleton sets prove a match. Otherwise either outcome
is possible. Check that all three branches together conserve both counts.

The 16-job control has one known joint save against two snapshots.
Only a tie on the first pair leaves this case open. Fuse those two jobs
into one item. All remaining candidate pairs compare two distinct items
among 15. Use the independent first-batch recurrence on those items.
Only a second tie permits a match. Keep this control out of the totals
weighted by enumerated history pairs.

## Compare choices

* Take the first available question, ordered by job numbers then left
  before right.
* Choose the question settling the most of the three answer categories.
  Break ties by the number of compatible history pairs settled, then
  fewer new positions, then the same order as above.
* Where both are available, compare asking the other desk about the
  original pair with applying that ranking to new pairs only.
* For a full-information comparison, read all first-save positions at
  both desks. This determines both complete orders. Count one position
  per decisive job per desk, less the two positions already obtained.

For each policy report cases where all, some or none of the three
possible answers settle the comparison. Count each answer once, then
separately weight by all compatible pairs of histories. Count new
(desk, job) positions per question. A row repeats one position only
when both questions share a job at the same desk. Separate those
questions from disjoint pairs and from questions at the other desk.
These denominators describe synthetic possibilities. Frequencies
in customer archives are unknown.

## Check the handoff

For each selected question and each complete branch use a concrete
compatible history at each desk. Choose the lexicographically first
remaining history at each small desk. For the wide control use explicit
orders with the first pair tied. Read the positions of both questions
from these histories. The three branches are alternative worlds. Issue
the first record and its permission anew when positions differ. Only
relative order enters the counts. Give the second record its own
permission bound to the exact plan. Add one incomplete control per
case by withholding a new position from the first branch.

Require Python and Node.js to issue and verify identical canonical
plans and answers matching the reference. Check one first-record read
for each plan operation and first, second, first for each answer
operation. For each answer, test a replacement first record, a replacement
second record and a first record replaced during the second lookup.
Keep the original permissions in all three tests. Count only successful
refusals. Sum canonical bytes and hash each packet stream separately,
appending one LF per packet for hashing. Use fixture order, then the
first relation, then before, together, after and incomplete.
