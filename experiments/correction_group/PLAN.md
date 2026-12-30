# Can a dashboard recover several corrections in one read?

30 December 2026. Fix this plan before measuring the public API.
An exploratory local run suggested that reconstructing the same
receiving journal for each approval was expensive. It also showed why
checking access row by row can leave an earlier row out of date.

## Comparison

Publish 2, 8 or 32 real approvals for distinct export claims. Add
unrelated reports to reach 128 or 2,048 events after one last Audit
failure. The desk misses that failure. Use both rollback journal and
WAL at the source. Both methods have their own receiver file, set of
prepared readers, source observer and SQLite permission connection.
A single synchronous host controls the publisher and all permissions.

- **Individual** refreshes each reader in turn on the same receiving
  store. Give it the same whole-display checks at the beginning and
  end, in addition to each reader's regular grant checks.
- **Group** reads the store once for the panel. It checks the complete
  ordered grant at the beginning and end and again before saving any
  fetched update. It counts all requested claims in a single pass.

Both methods must recover with one fetch. Time the entire operation until
the structured group is ready. Then repeat without a new report and
time a third read after reopening both readers and storage. Include
rechecking the original approvals and reopening the observer in that
third time. Keep the process, permission connection and host inputs warm.
Count all receiving journal reconstructions, including session setup,
and fetches. Exclude setup of the synthetic history, separate scoring,
wire encoding and peer verification from timings.

## Correctness and cost of withholding

Match every field against fresh individual verification. Require the
same bytes across methods and phases. Separately pass the six history
and group size combinations through Node.js. Verify the valid packet
and reject a changed generation, an altered row and a reordered group.

In each timed fixture also try a missing update, a grant change during
fetch, denial of one row and renewal before returning the group. Score
refusals outside timing. When one row is denied, check how many others
could be shown on their own. In a separate smaller fixture, publish
during the final sample. Withhold the entire display on a mismatch.

## Decision

Cross the 12 conditions with both method orders. Shuffle 24 pairs with
seed 88000 plus the zero-based pass number for each of three passes.
Use a fresh Linux process, one CPU, 64 MiB, no swap or network per pass.
Report median and maximum latency, receiving journal loads, fetches,
peak process RSS, refusals and the cost of grouping permissions.

Keep the group API optional only with exact agreement, no partial
displays on the planned failures, and at least twice as fast median
recovery and repeat reads for 32 approvals at 2,048 events. Report any
case where individual recovery is faster. This comparison measures the
whole workflow, including different access and counting strategies.
