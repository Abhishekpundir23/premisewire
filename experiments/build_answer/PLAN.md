# Can a local publication answer settle a disputed build history?

Use all 1,024 pairs from the [previous frozen study](../build_explanation/PLAN.md)
in order. Verify the input digest. Keep repeated cases. That study found
299 uncertain questions, including a 16-job control. For each question
use the same trusted capture histories and local saves for three comparisons.

* **One more poll.** Append a fresh copy of the queried worker's last
  snapshot with no changes to any job. Pin the extended histories. Check
  whether the possible orders or decision have changed. An unchanged
  later poll cannot show what happened between two earlier saves.
* **A local script.** Read two first publication numbers for the jobs in
  the question. Recover only their relative order when both are present.
  If either is missing, retain the original finding. Independently
  count the remaining schedules on each side, their intersection and
  whether the histories must match, must differ or remain uncertain.
* **A checked handoff.** Supply that same row to a host with independent
  permission to read it. Produce and verify the answer in Python and
  Node.js. Require exact agreement with the script and identical canonical
  bytes, including the unchanged original decision. Treat an answer as
  decisive only if all compatible histories support its conclusion.

## Fixed records and denominators

Reuse the [schedule reference](../build_explanation/reference.py).
Through six jobs, enumerate every order with ties consistent with the
observations and recording modes. For each of before, together and
after, pick the lexicographically first compatible schedule at the
queried worker showing that relation. Extract the two one-based save
numbers from that schedule. For the wide control use three explicit
witnesses and the independent first-batch recurrence. The full set of
orders for 16 jobs is too large to enumerate.

After the three complete rows, derive three incomplete rows in the same
order by withholding the first, the second or both numbers respectively.
Count every row once. This yields six answer trials per question. Count
original questions separately from records, and report distinct trusted
contexts separately from the full sample.

Also count every pair of compatible hidden schedules through six jobs.
For each complete relation the product of the remaining set sizes gives
the number of schedule pairs. The intersection size gives the number of
equal pairs. Report how many equal and unequal pairs the lookup can
identify and how many remain uncertain. This alternative weighting
emphasizes larger gaps. Neither weighting represents real-world frequency.
Only relative order is disclosed. Additional implications of exact
numbers or distances between them are outside this comparison.

## Verification controls

For each record and each runtime, reject a fabricated answer stating a
different relation with the corresponding counts. Reject the unchanged
packet against a replacement row of another revision under the original
grant. For each question also reject the first packet replayed with the
original explanation against the newly pinned extended histories. The
replay must fail before reading the archive. Require one archive read
per successful issue or verification. Report the total canonical answer
bytes excluding inputs, grants and framing. Hash the answer packets in
the fixed order with one LF appended to each only for hashing.

This measures reproducibility and correctness with synthetic trusted
inputs. It cannot verify the origin of a real archive, the likelihood of
missing rows, investigator time saved or willingness to pay.
