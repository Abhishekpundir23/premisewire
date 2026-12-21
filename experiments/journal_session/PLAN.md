# Can a reviewer keep up with corrections as its history grows?

This local plan fixes the cases and measurements before the timing run. It has no independent registration. The earlier observation that a reviewer spent much of a single update rebuilding a long journal motivated this study.

## Correctness comes first

Model a tool hire desk. Prior inspection and booking evidence supports lending the tool. A supervisor puts it on hold, then withdraws the hold. Compare two separate saves, one atomic save and a gap. Replace the inspection record, dispute it, then withdraw the dispute after a restart. Keep both questions about lending and inspection under review.

Run each history with full evidence and with cached events. Compare the original store and a session against explicit status and evidence keys, including every visible step, the returned finding and the distinction between missing and combined saves. Replay exact retries, try invalid retries and reopen from disk. Exercise a second writer that has already saved the same update or chosen a different publication history. Test changes to an earlier stored payload that leave the header intact. A discrepancy invalidates the comparison.

## Paired cost measurement

Use disposable SQLite files with default settings. Seed each with 0, 12, 124, 508, 1,020 or 2,044 publications. Every save contains one event. Deliver four more single-event saves, alternating a positive inspection and its withdrawal, then repeat the fourth delivery once. The largest case ends with 2,048 events. Run both evidence formats. Provide cached events in memory before starting the clock. Include validation of the supplied cache.

Use a separate, identically prepared file per method and round. Start all three from an existing store object. The ordinary method calls the store once per delivery. The persistent method enters a session once for the stream. The short method opens and closes a fresh session around each call. Supply the expected opening pin at each session entry and the trusted target with every delivery.

Measure session entry, individual calls, the retry and close with a monotonic clock. Keep the ordinary store's own connection costs inside each call. Include entry and exit in the short method's call times. Report both the first call and the four calls together, separating the persistent method's startup and teardown. Also report the total for the stream with the retry and all connection costs. Exclude preparation, watch evaluation and result checks. Check all returned journals against the sender and reopen each file for independent validation.

Discard two warm-up rounds per case. Measure twelve rounds, alternating all six method orders twice. Report medians, retain paired samples and count rounds won against the ordinary store. Give the short method's first-call result to show the cost of a one-off session. No latency threshold governs correctness. These synthetic cases with one writer and an uncontended local file do not measure operating costs for a customer.
