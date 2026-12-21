# When does a checked event cache earn its keep?

This is a local plan fixed before timing. The [session study](../journal_session/RESULTS.md) suggested that checking a list of every event again for each transfer can dominate processing. The earlier timings motivated the workload. Remeasure the baselines alongside the new method.

## Correctness before speed

Use one event venue with independent writers. Give a box office and an usher the same messages in different orders across writers. Vary the grouping of a ticket withdrawal and replacement at the usher. Compare separate saves, an atomic save and a gap. Change a different fact and correct it after reopening the receiver without the original cache.

Use inline evidence, an event list and a checked journal. Require agreement with explicit answers for the usher, even when a different receiver recorded different findings. Verify exact retries. Test altered old and new evidence, an extra unused event, a missing event, the wrong policy, the wrong target and different groupings of the same messages. Check both ordinary validation of lists and reuse of a checked history. Stop if agreement or a required rejection fails.

## Paired local timings

Start with 0, 12, 124, 508, 1,020 and 2,044 prior single-event publications. As in the session study, alternate a positive observation with its withdrawal. Deliver four more single-event saves and retry the last delivery once. Use separate SQLite files with identical initial state and one durable receiver session per stream.

1. **Inline** receives full evidence in every delivery.
2. **List** receives the compact frame and has each closing list of events available.
3. **Checked** receives the same compact frame and has each checked closing journal available from another receiver.
4. **Build** receives the compact frame and must construct the other receiver's initial journal and extend it for each new delivery from separate inline frames. Retain the closing cache for the retry.

Measure each stream including session entry and exit. Include source creation and updates in Build. Report those costs separately. Supply independent target pins and all incoming frames in memory. Count the bytes of these frames including the retry and, for Build, the cache feed. Exclude obtaining pins, network time, preparation of the cases, seeding the database, result checks and watch evaluation.

Separately time restarting the receiver without the source. Open a fresh store and session at the trusted closing pin and repeat the last delivery. For cached transfers recover the exact list or journal from the receiver's durable state. No new publications are supplied during this retry. Check all returned histories against the expected receiver after timing.

Discard two warm-ups per case. Run twelve paired rounds in three cycles of four balanced orders. Each method runs in each ordinal position once per cycle. Retain the paired samples. Report medians and compare the total stream time to both list and inline, including losses. No performance threshold determines correctness. These tests use local uncontended files.
