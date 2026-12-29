# Can a source reuse checked history between permission checks?

29 December 2026. Fix this comparison before timing the observer. A
[previous replay](../correction_answers/RESULTS.md) measured small journals
and supplied a pin from memory. This study charges for live access and
publication checks, and includes a delayed announcement.

## Workload

A writer corrects a failed export to passed. Audit publishes an additional
pass and then a failure. The first publication preserves the verdict but
changes the count. The second creates a conflict. A SQLite reader misses
both pushes and asks for each update separately. Keep both independently
trusted change boundaries and the same review, grant and receipt checks.

Vary final event count over 8, 128, 512, 1,024 and 2,048. Place one block
of unrelated assertions and retractions before or after the correction.
Run each combination in SQLite rollback journal and WAL modes, giving 20
conditions. The reader and permission store use their default local
journaling modes. No remote service or language model participates.

## Readers

All readers consult a separate SQLite permission database on every grant
sample. It holds the authorized pin and a display generation. Revoke and
renew access without advancing the pin. Reject an old receipt after renewal.

- **Full** rebuilds the source journal for each pin check and fetch.
- **Observer** opens at a trusted pin, checks the live source using one
  read-only connection and reuses the verified journal while it is current.
- **Announcement** uses the host pin alone during display. It still reads
  and verifies the source when fetching an update. This cheaper comparison
  requires announcements to stay synchronized with publication.

Time a warm display from a retained reader journal, recovery of the
conflicting report through the SQLite reader and display after closing and
reopening the observer and reader. Include every live grant lookup in each
operation. Reopening includes obtaining the opening pin from the host.
Exclude preparation, publishing, independent scoring and receipt checks
outside those operations. Audit both received frames, answers and text.

Separately delay the host announcement after a new source failure. Count
any answer displayed from the old pin. This probe is outside timing so
the recovery measurement always includes the first read after publication.

## Decision

Keep the observer optional only if it preserves the full reader's answers
and refusals, refuses the delayed announcement, and lowers median warm
display **and** recovery time at 2,048 events. Include any increase in
reopen cost or memory. Do not remove grant checks to improve results.

Run each method in a fresh Python process, on one Linux CPU with no swap
or network. Rotate method order over three passes. Shuffle the same 20
conditions with seed 86000 plus the zero-based pass number for each method.
Report median and maximum elapsed times, peak process RSS, bytes in the
recovered frames and logical bytes read during each timed operation.
Use Linux [process I/O counters](https://man7.org/linux/man-pages/man5/proc_pid_io.5.html).
Subtract the first counter sample's byte length from the change in `rchar`.
This counts bytes returned by reads, including cached reads. It cannot
estimate physical disk traffic. Retain no raw journal or evidence in the
published results.
