# When a second reviewer already has the evidence

**Reuse a checked journal when another local workflow already has the exact closing events.** With 2,044 earlier saves, four updates and a retry took 19.348 ms with that journal and 53.382 ms with an event list. Reusing the journal cut elapsed time by 63.8% in this case. Inline evidence took 19.374 ms. A difference that small tells us little about speed.

Without a ready source, consider inline evidence first. Building a separate journal for the same stream took 36.584 ms including delivery to the reviewer. This was faster than repeatedly checking the list in this long case. It also required a separate supply of evidence.

## Who saw the ticket change?

A concert guest switches seats. The usher sees the guest list before the ticket. The box office sees those two writers in the opposite order. Both receive the same withdrawal of the old ticket and issue of the replacement. The box office can supply every event, yet the usher needs the usher’s own publication history to decide whether admission was ever interrupted.

The [venue replay](./__init__.py) asked whether admission lost support and then regained it during the seat change. Each cell shows the answer at the usher’s desk. A gap means the desk does not know where the saves fell.

| Usher’s saves | Box office separate | Box office atomic | Box office gap |
| --- | --- | --- | --- |
| Separate | Yes | Yes | Yes |
| Atomic | No | No | No |
| Gap | Unknown | Unknown | Unknown |

We ran all nine pairs with inline evidence, compact frames backed by a list and compact frames backed by a checked journal. In six pairs the desks had different findings. All three methods preserved the usher’s verdicts, evidence IDs and watch reports. A later name match conflicted with admission. The usher reopened the database without the original source, verified a retry from local evidence and accepted an inline correction that restored support.

Each of the 27 runs checked the source pin as a target, a target for a different grouping and a frame claiming a different grouping. Both cached methods also tried a changed old ticket, changed new ticket, missing replacement, unused lobby report and different policy. The old ticket had already been withdrawn by the end of the delivery. All 342 attempts across initial delivery and retry were refused. Full evidence transfer checks and the cached paths also rejected 81 truncated retries. These are deliberate errors with known answers. They do not estimate field failure rates.

## What the reviewer paid

We repeated the [SQLite session workload](../journal_session/RESULTS.md) with four methods. Each method starts from a seeded receiver database, enters one session, applies four one-event updates, repeats the last delivery and closes. Each update asserts or withdraws an inspection. The largest file ends with 2,048 events.

- **Inline** carries full evidence in each frame.
- **List** supplies a compact frame and a ready list of closing events. The receiver validates the list on every call.
- **Checked** supplies the same compact frame and a ready journal from a different receiver. The reviewer still checks the starting history, closing state and independent target.
- **Build** constructs that other journal from a full opening frame, advances it with four inline updates and reuses it for the retry. These costs are included.

Times are medians in milliseconds. The last two columns count paired rounds in which each method took less time than List and Inline respectively, out of twelve for each baseline.

| Earlier saves | Inline | List | Checked | Build | Checked wins vs List / Inline | Build wins vs List / Inline |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0.951 | 1.031 | 0.955 | 1.044 | 12 / 5 | 5 / 1 |
| 12 | 1.055 | 1.365 | 1.079 | 1.254 | 12 / 2 | 11 / 0 |
| 124 | 2.043 | 4.217 | 2.079 | 3.177 | 12 / 5 | 12 / 0 |
| 508 | 5.614 | 14.101 | 5.601 | 9.931 | 12 / 8 | 12 / 0 |
| 1,020 | 10.303 | 27.328 | 10.368 | 18.813 | 12 / 5 | 12 / 0 |
| 2,044 | 19.374 | 53.382 | 19.348 | 36.584 | 12 / 5 | 12 / 0 |

Checked finished sooner than List in 72 of 72 pairs and sooner than Inline in 30 of 72. Build beat List in 64 pairs and Inline in just one. With an empty opening, the median for Build exceeded the median for List. These methods answer different provisioning questions. List and Checked assume that someone else already supplied the exact events. Build pays to obtain a separate checked history from in-memory frames.

### Where the time and bytes went

Entry includes reading and validating the receiver’s saved history. Writes sum the four receiver calls after entry. The last two timing columns measure source initialization and the sum of the four source updates for Build. Each column has its own median. Session exit, loop overhead and the other receiver costs are in the stream totals above.

| Earlier saves | Checked entry | Checked writes | Checked retry | List writes | List retry | Build source start | Build source updates | Build bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0.075 | 0.851 | 0.021 | 0.907 | 0.041 | 0.024 | 0.068 | 421 |
| 12 | 0.203 | 0.846 | 0.022 | 1.068 | 0.081 | 0.131 | 0.061 | 589 |
| 124 | 1.176 | 0.871 | 0.021 | 2.583 | 0.449 | 1.038 | 0.068 | 2,157 |
| 508 | 4.493 | 1.053 | 0.023 | 7.844 | 1.705 | 4.141 | 0.088 | 7,533 |
| 1,020 | 9.007 | 1.289 | 0.025 | 14.861 | 3.381 | 8.322 | 0.109 | 14,701 |
| 2,044 | 17.942 | 1.352 | 0.027 | 28.572 | 6.790 | 16.710 | 0.132 | 29,037 |

The five receiver frames including the retry totaled 250 bytes for Inline and 185 bytes for either cached method. The latter saves 26% of frame bytes in this fixture. The Build column adds one full source snapshot and four source updates. It includes a 36-byte opening frame even with no earlier events. All counts exclude separately trusted pins and any transport envelope. A checked journal remains local.

### Restart after losing the source

A separate timer opens a fresh store and session at the trusted closing pin, replays the final delivery once more and closes. The restart function gets no source cache. List materializes the events from the reopened receiver. Both journal methods use the reopened receiver itself as evidence for this exact retry. This works because the receiver already committed those messages. A future update needs its own new evidence. The restart uses fresh objects in the same process with no attempt to evict filesystem caches.

| Earlier saves before the four updates | Inline | List | Checked | Build |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 0.250 | 0.278 | 0.258 | 0.258 |
| 12 | 0.366 | 0.421 | 0.369 | 0.367 |
| 124 | 1.324 | 1.776 | 1.335 | 1.356 |
| 508 | 4.724 | 6.469 | 4.722 | 4.699 |
| 1,020 | 9.333 | 12.727 | 9.321 | 9.302 |
| 2,044 | 18.426 | 25.267 | 18.388 | 18.323 |

## Reproduce

The [local plan](PLAN.md) preceded timing. After a preliminary run, journal lookup changed to search from the latest publication for a retry. We reran the entire [comparison](timing.py) on the final implementation with the same plan. The tables use only that second run. There was no independent registration or held-out workload.

We used an Apple silicon Mac, Python 3.12.13 and SQLite 3.53.4 with default settings. We used separate temporary files, discarded two warm-ups for each size and measured twelve rounds. In each block of four, each method occupied every position once and immediately followed each other method once. Medians use integer nanoseconds rounded down before display. Verification follows the timer. No network, pin acquisition, watch evaluation, fixture preparation or database seeding is timed. These are uncontended synthetic streams.

From the checkout, the first command produces deterministic replay results. The second validates them and measures a new set of paired samples.

```sh
PYTHONPATH=src python3 -m experiments.journal_cache > cache-study.json
PYTHONPATH=src python3 -m experiments.journal_cache.timing > cache-timing.json
```

The replay SHA-256 digest including the final newline is `1a11411d1ad22d39123f6b50798bea3702a8a1fd7aa078ad700627d2a334803a`. The local timing file behind these tables had digest `0454bdbb7945be79b23d1d498a003300c9fe72cdea7e3c35353dce1bf1819c7c`. A new timing run will vary.
