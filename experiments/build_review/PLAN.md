# Comparing two saved build histories

Use only synthetic `capture-github` files for the selected checks of one attempt.
Both desks start before any decisive job completes. Each desk supplies ordered
polls and identifies whether each addition was published in a single recorded
commit or whether only the snapshots survive.

## Freeze before running either reviewer

* In the [matrix](cases.py) three jobs finish in fixed order. Their conclusions
  are all successful, pass/fail/pass, timeout/pass/skipped, or
  skipped/cancelled/neutral. Each desk keeps both endpoints and any of the
  four subsets of its two intermediate polls. Test both publication modes,
  giving 8 × 8 pairs per outcome and 256 pairs in total.
* Add 17 controls for repeated polls, status-only changes, stale or independent
  observations, failure, timeout, conflicting publication order and wider
  batches. Include cases on both sides of 256 possible schedules.
* Test 17 invalid inputs at collection. They include changing attempts,
  job omissions, regressions, nulls and conflicting terminal observations.
* SHA-256 over canonical JSON of `[list(pairs()), list(invalid())]` is
  `6def3a1df3c4a351c78df387e4ce263469369f86d758b0f9e89ae15f5d405c16`.

## Measures

The [local Python script](direct.py) assumes trusted, ordered, compatible
inputs. It reads job conclusions directly. Within one attempt each job can
add at most one fact. The aggregate can leave unknown only once, so the
closing verdict fixes the compressed verdict sequence. For evidence, count
ordered partitions between mandatory observed sets. Two possible histories
can agree only when their closing sets are identical and their combined
mandatory sets form an inclusion chain. A recorded commit sequence permits
no extra sets. Check this calculation separately by exhaustive enumeration
on the three-job matrix.

Compare each answer, the possible schedule counts and the shared history
counts. Require exact equality except when a reader deliberately withholds
results above the schedule limit. Report those missed resolutions. Count
how often closing evidence alone implies agreement where the history differs
or remains uncertain.

Require Python and Node.js to produce identical trusted contexts and report
bytes and to verify every packet. Per pair, reject a changed conclusion,
a trailing newline, changed publication authority and reordered captures
under the original context. Also reject removal of a repeated poll.
Accumulate packet bytes and hash packets in order with one LF after each for
hashing only. Exercise a positive and negative CLI workflow using actual
temporary files. Count invocations from already saved inputs, including
independent verification separately. No timings, customer data or sales
estimates enter the comparison.
