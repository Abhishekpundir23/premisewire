# What can one archive lookup settle?

A worker saved one set of job results before another. A second worker retained
only snapshots. When both final decisions agree, can asking which of two
jobs the second worker saved first settle whether the evidence histories
match? Treat a single save containing both results as a third possible
answer. The question concerns publication at one worker. It says nothing
about GitHub execution times.

## Cases fixed before measuring

Use 1,024 pairs from [cases.py](cases.py) in this order.

* Repeat the 256 matrix pairs and 17 controls from the [build review
  study](../build_review/PLAN.md), including stale views, duplicate polls,
  skipped jobs and batches as large as 16.
* Give three successful checks all 13 possible orders with ties. For every
  order, keep every observed step. Treat each view either as the complete
  sequence of recorded saves or as snapshots that may omit intermediate
  saves. Pair the 26 views in both directions, including self-pairs, for
  676 ordered comparisons.
* For four successful checks, compare all 75 fully recorded orders on the
  left with opening and closing snapshots on the right.

The SHA-256 of the canonical JSON encoding of `list(pairs())` is
`ba22db3f60c61ae22c0fa3ba506b8eb0d4f800b7c7ad4fbd46326095f3c14f3c`.
The studies reuse observations and some pairs. The counts have no assumed
customer frequency.

## Check each packet

Reconstruct admissible schedules directly from the raw job conclusions.
For up to six jobs, generate every ordering and grouping compatible with
the two sets of observations. Check the reported evidence relation, counts
and first conflict. In ambiguous cases require an actual shared example,
an alternative allowed at the questioned worker and a pair of jobs that
distinguishes them within the cited interval. Condition the schedules on
each of the three possible answers to verify every remaining count and
decision. Check the single 16-job case separately by counting choices of
the first nonempty set of results. Check the original five-field result
against the [standalone calculation](../build_review/direct.py).

Compare the product question with the first unresolved job pair in
ascending position order, preferring the left worker for the same pair.
For each strategy, count how many of the three answers settle the evidence
comparison and how many leave it unresolved. Compare the strategies per
case and count questions that guarantee resolution regardless of the
answer. Each answer category counts once. This measures logical coverage.
The relative frequency of ties, orderings and unavailable records is
unknown.

Require Python and Node.js to rebuild the trusted context, produce the
same bytes and verify the packet. Each must refuse a changed count, a
changed question or reason, a trailing newline and a different recording
mode. Count canonical packet bytes and hash the packets in order, adding
one LF per packet for the digest only.
