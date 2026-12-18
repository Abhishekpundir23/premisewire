# When does a withdrawal index pay for itself?

For a worker that polls frequently, an index can save repeated checks of every live offer. With four withdrawals among 512 offers, the median poll took **0.169 ms** with PremiseWire and **0.608 ms** with a single application SQL query. Issuing an offer cost more with PremiseWire. When all 512 offers changed, the SQL query returned the complete list faster.

## Measured costs

Times are in milliseconds. Issue covers one offer, including the evidence check. Change covers one local grant revocation and any resulting queue writes. Empty and ready measure fetching the whole outstanding withdrawal list before and after the change. The SQL and loop readers use the same application store, so they share issue and change measurements.

| Affected / issued | Reader | Issue | Change | Empty | Ready | Database KiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 4 / 8 | Application loop | 1.209 | 0.401 | 0.157 | 0.174 | 76 |
| 4 / 8 | Application SQL | 1.209 | 0.401 | 0.101 | 0.126 | 76 |
| 4 / 8 | ReviewOutbox | 1.470 | 0.460 | 0.104 | 0.165 | 100 |
| 4 / 128 | Application loop | 1.098 | 0.437 | 1.024 | 1.055 | 128 |
| 4 / 128 | Application SQL | 1.098 | 0.437 | 0.216 | 0.245 | 128 |
| 4 / 128 | ReviewOutbox | 1.372 | 0.487 | 0.107 | 0.169 | 136 |
| 4 / 512 | Application loop | 1.099 | 0.452 | 3.853 | 3.862 | 312 |
| 4 / 512 | Application SQL | 1.099 | 0.452 | 0.583 | 0.608 | 312 |
| 4 / 512 | ReviewOutbox | 1.373 | 0.471 | 0.106 | 0.169 | 292 |
| 512 / 512 | Application loop | 1.252 | 0.473 | 5.563 | 7.674 | 428 |
| 512 / 512 | Application SQL | 1.252 | 0.473 | 1.267 | 4.219 | 428 |
| 512 / 512 | ReviewOutbox | 1.590 | 0.735 | 0.107 | 7.516 | 388 |

For the sparse 512-offer case, multiplying the extra median issue cost by 512 gives about 140 ms. Each idle scan saves about 0.48 ms against SQL. It would take roughly 294 such scans to offset that estimate if the queue stayed that size. That is a calculation from these medians. It excludes new arrivals, replies, changing queue size and delivery time. A worker that checks only after a known change may see little benefit.

## What ran

[The benchmark](cost.py) issues distinct requests to Packaging for the same Audit field. Only the affected offers include Brief in their bound queue. One SQLite transaction revokes Brief. Each reader must return all the expected routes, requests and exact notices in order. Local sequence numbers can differ.

- The [application loop](application.py) checks saved tickets individually. The second application reader evaluates the same ticket and publication conditions with one SQL query over those saved JSON arrays. Both assemble the same withdrawal objects.
- ReviewOutbox validates the saved route binding, reads its pending index and returns pages of at most 100 records. The 512-result case pays for six separate opens. The application uses one connection per scan. Every reader opens and closes its own connection within the timed interval.
- One Apple silicon Mac ran Python 3.12.13 and SQLite 3.53.4. Five independent stores per method and size ran in alternating order. Each trial took the median per-offer issue time, timed one change and used 11 timed polls per phase after one warm-up. The table reports the median across the five trials. File size includes the underlying review database after the change.
- These are warm, single-worker measurements with temporary local files. They exclude message delivery and acknowledgements. Caches, platform and lock contention can alter the result. A custom implementation could also maintain its own index. The [restart study](RESULTS.md) compares correctness separately.

Reproduce the comparison with Python 3.11+ and an SQLite build with JSON functions. Each row in the JSON output reports times in nanoseconds and size in bytes.

```sh
PYTHONPATH=src python3 -m experiments.withdrawals.cost
```
