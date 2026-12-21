# Should a receiver ask for missing records?

**Keep inline delivery as the default.** The [fixed rule](PLAN.md) cut total bytes by 44% at 10 Mbit/s with a shared request, yet only seven of 18 histories finished sooner than inline. Across the four profiles, Choose asked 21 times and beat inline on 16 of those requests. An extra 2 ms per request made choosing more useful against a strategy that always asks when possible. The median paired elapsed difference against inline was small and unfavorable in every profile.

## Measurements

The [18 held-back histories](cases.py) cover refunds, software releases and freight. Sixteen have a second checked journal ready. Two have none. **Inline** sends all new records. **Ask** requests missing records whenever that journal exists. **Choose** inspects local evidence and the link profile before deciding. A shared request incurs zero extra round-trip delay. Each nonempty message uses gzip level 6 only if smaller.

Each row counts one approved first delivery per history. Inline totaled **88,791 bytes** in each profile. Ask totaled **51,036**, including 16 inventories. A miss means Choose skipped an available journal where Ask beat Inline on paired elapsed time.

| Mbit/s | Extra ms | Choose requests | Choose bytes | Faster partial deliveries vs Inline | Misses |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0 | 8 | 49,697 | 6 | 2 |
| 10 | 2 | 6 | 51,391 | 5 | 0 |
| 100 | 0 | 7 | 51,702 | 5 | 2 |
| 100 | 2 | 0 | 88,791 | 0 | 0 |

### Paired comparisons

For each history take the median of six paired differences, baseline minus Choose. Then take the median over 18 histories. Positive savings favor Choose. Wins and losses cover all 18, including trials that sent identical bytes. CPU covers both endpoints. Selection is the elapsed time to decide, including discarded inventories.

| Mbit/s | Extra ms | Baseline | Wins / losses | Elapsed saved µs | CPU saved µs | Worst elapsed loss µs | History |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 10 | 0 | Inline | 7 / 11 | −14.42 | −17.00 | 1,102.02 | `freight_label` |
| 10 | 0 | Ask | 8 / 10 | −3.22 | −3.75 | 515.71 | `freight_shared` |
| 10 | 2 | Inline | 8 / 10 | −19.28 | −43.75 | 3,555.00 | `refund_copy` |
| 10 | 2 | Ask | 12 / 6 | +1,608.68 | +82.75 | 259.21 | `release_log` |
| 100 | 0 | Inline | 6 / 12 | −11.47 | −12.00 | 106.75 | `refund_copy` |
| 100 | 0 | Ask | 7 / 11 | −12.31 | −3.50 | 227.29 | `freight_seal` |
| 100 | 2 | Inline | 3 / 15 | −21.34 | −21.75 | 382.12 | `release_log` |
| 100 | 2 | Ask | 17 / 1 | +2,993.60 | +64.75 | 1.96 | `refund_offline` |

Median selection cost was 43.10, 82.59, 19.46 and 32.56 µs in profile order. Choose missed `release_repeat` at both shared rates, `release_sample` at 10 Mbit/s and `freight_seal` at 100 Mbit/s.

In `release_log` at 10 Mbit/s with a shared request, Choose sent 2,957 bytes against 14,676 inline and saved 13.57 ms. All five losses on actual requests involved duplicate attachments in `refund_copy` and `freight_shared`. In the worst case, `refund_copy` at 10 Mbit/s with 2 ms extra, the local samples looked diverse, but the unseen writer repeated them. Inline compressed both together to 4,975 bytes. The partial exchange cost 5,223 bytes plus the extra round trip.

### Refusals outside the timers

Python and Node agreed on choices and message bytes for 72 deliveries. Each reader accepted all 72 exact retries without extra saves and refused 144 competing corrections across initial delivery and retry.

These separate Python fault checks count bytes through refusal. Each row counts 18 wrong exchanges and 18 wrong responses alone after a valid save. For the last two columns, we replaced the local journal with the rival history in all 18 cases, including both previously unavailable journals. Any inventory sent to the approved publisher then failed immediately. No fallback ran.

| Method and profile | Wrong exchange bytes | Repeated response bytes | Abandoned requests | Inventory bytes lost |
| --- | ---: | ---: | ---: | ---: |
| Choose, 10 Mbit/s shared | 49,696 | 48,703 | 12 | 2,888 |
| Choose, 10 Mbit/s +2 ms | 51,393 | 50,621 | 10 | 2,422 |
| Choose, 100 Mbit/s shared | 51,703 | 50,790 | 12 | 2,888 |
| Choose, 100 Mbit/s +2 ms | 88,809 | 88,809 | 0 | 0 |
| Inline, any profile | 88,809 | 88,809 | 0 | 0 |
| Ask, any profile | 51,023 | 48,949 | 18 | 4,203 |

## Limits and follow-up

The [Python measurement](timing.py) used two warm-ups followed by all six method orders per history and profile, giving 1,296 recorded calls. Local sleeps imposed transfer and extra request delays. Median excess waiting across 324 calls per profile was 851, 1,687, 118 and 293 µs respectively. Scheduler noise can obscure small differences. No live network, storage, authorization, cache construction, acknowledgments, retry or watch evaluation entered the timings.

**Post hoc sensitivity check.** Replacing actual wait in each elapsed sample with the requested transfer and extra delay gave median paired savings against Inline of −12, −43, −12 and −23 µs in profile order. These estimates still include other scheduling effects.

A [post hoc counterexample](ambiguity.py) held the receiver inputs fixed. Both inline updates were 2,144 bytes raw. With compression, inline cost 946 bytes for shared attachments and 1,707 for independent ones. Partial cost 1,198 either way. Local evidence alone cannot guarantee the cheaper choice. Check representative histories before opting in.

## Reproduce

```sh
PYTHONPATH=src python3 -m experiments.journal_route
PYTHONPATH=src python3 -m experiments.journal_route.timing > route-timing.json
shasum -a 256 route-timing.json
PYTHONPATH=src python3 -m experiments.journal_route.ambiguity
```

The original timing JSON with final newline on Python 3.12.13 and zlib 1.2.12 had SHA-256 `fc749abc0a8db7e4ffaf56f123993bb23d7df9b42580910d21468157d4e72445`. Fresh timings change the digest.
