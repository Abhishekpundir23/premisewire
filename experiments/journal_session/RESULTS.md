# When does it pay to keep a reviewer open?

**Keep a session open for a stream of updates.** With 2,044 earlier saves, four more saves plus one retry took 19.576 ms through a single session and 95.251 ms through ordinary store calls. This includes the work to open and close the session. Opening a new session per call took 95.339 ms. These are medians with full evidence on one Mac.

For a single delivery, the ordinary API remains a good default. A newly opened session still has to verify all the prior saves. Its first delivery including startup and close was faster than the ordinary store in four of the twelve cases by median time. Differences of a few microseconds can be noise.

## What the desk had to remember

In the [tool hire example](./__init__.py), a booking and an inspection supported lending a tool. A supervisor then put the loan on hold and withdrew the hold. After both messages the tool was available in all three histories. The recorded saves determined which questions a second shift could answer.

| Saved history | Was a conflict visible? | Did the decision leave and return to supported? |
| --- | --- | --- |
| Separate saves | Yes | Yes |
| One atomic save | No | No |
| Missing boundary | Unknown | Unknown |

The desk then replaced the inspection form without changing the decision. A fault report disputed the inspection, leaving lending undecided. A fresh reviewer reopened the database before the supervisor retracted the report. Lending regained support.

For each history we tried both evidence formats. Each method applied 24 updates, confirmed 24 exact retries and rejected 24 truncated retries. The ordinary store and the persistent session produced identical watch reports. The application key specified lending and inspection verdicts and active evidence IDs by hand. The runner checked the steps and findings against those keys, verified the receipt contents against full replay and reopened the files to check their complete histories. This restart uses fresh objects in one process.

Separate tests gave a second SQLite writer a chance to commit while the session was idle. All six sessions accepted an update already saved by the second writer. Six refused an alternative grouping of the same events. In six further trials we changed an earlier publication through SQLite, preserving its length and the journal header. Both the session and a fresh read rejected that history. This tests writes through another SQLite connection. It does not test raw edits to a file beneath SQLite.

## Four saves and one retry

The [fixed plan](PLAN.md) used a simpler load for timing. Each save contains a single inspection or withdrawal. The final delivery is repeated after the fourth save. An existing store object is available for all methods. Each round uses a fresh, separately seeded SQLite file for each method.

- **Ordinary** calls the store directly on every delivery.
- **Persistent** enters one session at the trusted opening pin and exits after the retry.
- **Short** opens and closes a new session around each delivery, including the retry.

All times below are milliseconds. The totals include entry, four calls, retry and exit. Persistent finished sooner than ordinary in all 144 measured pairs. Short did so in 49 of 144. These counts come from twelve rounds for each row and describe an uncontended local workload.

### Full evidence in each update

| Earlier saves | Ordinary | Persistent | Short | Short wins out of 12 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1.370 | 0.960 | 1.475 | 3 |
| 12 | 1.928 | 1.163 | 2.008 | 3 |
| 124 | 6.871 | 2.114 | 6.968 | 1 |
| 508 | 23.636 | 5.532 | 23.701 | 5 |
| 1,020 | 48.037 | 10.505 | 48.237 | 3 |
| 2,044 | 95.251 | 19.576 | 95.339 | 5 |

### Events supplied from a cache

| Earlier saves | Ordinary | Persistent | Short | Short wins out of 12 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1.595 | 1.063 | 1.572 | 6 |
| 12 | 2.322 | 1.429 | 2.329 | 5 |
| 124 | 8.929 | 4.296 | 9.097 | 3 |
| 508 | 32.981 | 14.326 | 32.852 | 6 |
| 1,020 | 65.484 | 27.366 | 64.853 | 6 |
| 2,044 | 130.332 | 55.250 | 130.432 | 3 |

A cached transfer refers to an exact closing event list already available to the reviewer. It saves wire bytes. Checking that list again for each call costs time, even after opening the session. At the longest prefix, the persistent session cut elapsed time by 79.4% for full updates and 57.6% for cached ones relative to ordinary calls.

## How much of the cost was startup?

The first two timing columns measure a single delivery, including connection costs. The last five describe the persistent session. Its first warm update is also included in its four writes. Each column uses its own median, so adding columns can differ from the median total.

| Evidence | Earlier saves | Ordinary first | Short first | Enter | First warm | Four warm writes | Retry | Close |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 0 | 0.282 | 0.302 | 0.078 | 0.214 | 0.855 | 0.018 | 0.008 |
| Cached | 0 | 0.302 | 0.313 | 0.076 | 0.234 | 0.931 | 0.042 | 0.009 |
| Full | 12 | 0.407 | 0.426 | 0.201 | 0.220 | 0.907 | 0.017 | 0.008 |
| Cached | 12 | 0.470 | 0.482 | 0.201 | 0.279 | 1.133 | 0.083 | 0.008 |
| Full | 124 | 1.395 | 1.417 | 1.173 | 0.236 | 0.911 | 0.020 | 0.010 |
| Cached | 124 | 1.801 | 1.831 | 1.159 | 0.659 | 2.661 | 0.452 | 0.009 |
| Full | 508 | 4.758 | 4.742 | 4.455 | 0.280 | 1.025 | 0.031 | 0.010 |
| Cached | 508 | 6.659 | 6.534 | 4.523 | 2.034 | 7.880 | 1.734 | 0.015 |
| Full | 1,020 | 9.408 | 9.587 | 9.096 | 0.388 | 1.321 | 0.047 | 0.014 |
| Cached | 1,020 | 12.723 | 12.762 | 9.008 | 3.747 | 14.887 | 3.418 | 0.012 |
| Full | 2,044 | 18.745 | 18.550 | 18.103 | 0.424 | 1.360 | 0.076 | 0.014 |
| Cached | 2,044 | 25.763 | 25.700 | 18.476 | 7.473 | 29.152 | 7.148 | 0.019 |

The [timer](timing.py) used Python 3.12.13, SQLite 3.53.4 and temporary databases with the default settings on an Apple silicon Mac. We discarded two warm-ups and ran all six execution orders twice per row. The runner retains the individual times in its JSON output. The medians use whole nanoseconds rounded down before display. The same process ran the methods sequentially. Results include cache validation and durable calls, and exclude input preparation, initial seeding, cache retrieval, result verification and watch evaluation.

The comparison changes both connection reuse and reconstruction of saved history. It cannot assign the savings to either change individually. It does not measure throughput under competing writes, how often another writer invalidates the retained history, or customer impact.

## Reproduce from the checkout

The first command checks the application cases and emits deterministic JSON. The second runs those checks again and measures new temporary files. The timings depend on the machine and filesystem.

```sh
PYTHONPATH=src python3 -m experiments.journal_session > session-study.json
PYTHONPATH=src python3 -m experiments.journal_session.timing > session-timing.json
```

The SHA-256 digest for the first file including its final newline is `df8d1e4cebaf4af64b0bbd2a11f4570a595a3fc6e9864b83de9f0685bc0b448e`. The local measurement file used to produce these tables had digest `dffeb380700dfcbdcd536da5c9525b9e05e249f54f5ce0090b26488fceccb671`.
