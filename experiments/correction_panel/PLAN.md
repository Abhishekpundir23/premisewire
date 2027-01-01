# Keeping independently authorized answers visible

Fix this plan before timing. An exploratory host simulation suggested that
flattening the explicitly selected sections into one group could preserve
more useful answers. The effective comparison is against individual readers
that already share one journal and one host decision.

## Workload

Use the existing export [fixture](../correction_group/fixture.py). QA has
corrected 8 or 32 reports. Audit disputes the last one. Read a current store
with 128 or 2,048 events, in a single synchronous host. Readers and the
publication observer are already open. Run six scripted permission patterns
at each size. Deny none, all, the first row, the first four rows, every
fourth row starting at the first, or every other row starting at the first.

Compare four display policies on the same history and grant table.

- **Whole** requires the entire dashboard.
- **Four** requires complete consecutive sections of four.
- **Independent** treats each row as a separate section.
- **Individual** selects the same rows as independent. Give the prepared
  readers one checked journal and one serialized host decision. Check the
  whole decision again before display. This is a strong timing baseline.

The first three use the same panel API. The host authorizes the exact
ordered set before opening any row. Always deliver at most one group,
including for the policy with several visible sections. An empty decision
must open no readers, read no journal and send no packet. The host
serializes permission changes with the final decision to display.

## Checks

Compare every answer with fresh individual verification. Require exactly
the selected approval lookups, byte equality with the expected group and no
placeholder, position, denied claim name, denied approval digest or denied
closing pin in the bytes. Measure available and visible rows, unnecessary
withholding, packet bytes, grant queries and journal reads.

Outside timing, use a Node.js host with the trusted approvals and separate
journal access. Reconstruct the layouts and selected grants independently.
Check each panel against its own selection. Reject changes to the answer,
permission and selected set. Separately interrupt one multi-section display
at each of three points in each history, during resolution of a later
section, during the panel's last check, and after encoding at the host's
display boundary. Withdraw permission, renew it or advance the publication.
All nine combinations must withhold the result. Never retry a failed panel
with fewer rows.

## Timing

Run both SQLite source modes. Cross all four method orders in a balanced
Latin square with each size and mode. Shuffle each of three passes with
seed 89000 plus pass number, starting at zero. Use a fresh Linux process
per pass with one CPU, 64 MiB, no swap and no network. Record peak process
RSS. Time selection through canonical encoding and the last host decision.
Include an empty decision's refusal. Exclude fixture setup, grant changes,
fresh scoring, peer verification and the separate interruption tests.

Report the deterministic availability totals once per unique workload.
Report timing on equal useful work, separately for empty requests. Give
medians and maxima, including the largest full dashboard and the case with
one denial. Keep the API only with exact agreement, no partial releases,
and a useful availability gain on independent claims. There is no speed
target. Faster refusal cannot substitute for a successful display.
