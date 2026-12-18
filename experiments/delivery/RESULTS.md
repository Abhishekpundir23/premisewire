# Recovering a local review after the sender exits

**An ordinary SQLite outbox matched ReviewDelivery in all 12 schedules and recovered lost replies a little faster here.** Both registered eight eligible arrivals exactly once. Four of the five lost replies were recoverable even though the recipient could no longer read the answers. A receipt records an earlier arrival. Permission to read is checked separately.

| Method | Eligible requests | Local writes | Extra writes | Recovered replies | Readable on retry |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct review plus an unconditional append | 10 | 15 | 5 | — | 7 |
| [Application queue and recipient](outbox.py) | 8 | 8 | 0 | 5 | 4 |
| ReviewDelivery | 8 | 8 | 0 | 5 | 4 |

No method committed a stale arrival, lost an eligible request, returned a wrong or stale answer or withheld a valid read. A request is eligible if at least one scheduled attempt met the method's requirements. One request can qualify at both attempts. A write means a local arrival marker, with no human display, external message or business action.

## What was interrupted

Each schedule uses its own synthetic [review desk](../../examples/review_tool_demo.py). Three successive Python interpreters run the following batches. Each exits before the next starts. They share files, a trusted route and the test script. The harness passes no in-memory queue, saved receipt or draft digest between workers.

1. Publish three builds. Pin two ordered fields and the saved draft. Enqueue the request in both durable systems.
2. Discover outstanding work, attempt arrival and discard all receipts before sender acknowledgement. One schedule skips this step entirely.
3. Rediscover work, retry delivery, acknowledge actual arrivals and independently request the fields under current access. Compare typed JSON against the expected status and Boolean from the job history.

Both queues share the same review checks and local SQLite authority. The application takes a write lock across validation, inserts a unique recipient key and closes the queue entry against that key. ReviewDelivery checks the files first, then rechecks authority when committing its arrival. SQLite triggers count recipient writes independently of API return values. The [contention experiment](contention.md) tests whether the publisher can advance while a checkpoint read stalls.

- Three requests first reach the recipient on retry after the skipped attempt, a restored draft or a restored feed.
- Five arrivals precede lost replies. One stays readable. Revocation, another build, removal of the draft and confirmation of a pending review each prevent a new read while allowing the earlier arrival to be acknowledged.
- Four requests stay pending after early revocation, an early rerun, a missing draft or a draft in the wrong order.
- The direct host knows its fixed template and calls `review_values` on each attempt. It can ignore the draft. A successful read triggers a deliberately unconditional test append. The extra appends occur on the unchanged retry, the missing, restored and removed drafts, and the wrong order. Reads alone cause no such effect. Revocation and reruns prevent fresh reads here too.

## Private state and the older handoff

Across the 12 desks, ReviewDelivery retained 12 records. The application retained 12 queue records plus eight recipient keys. Both kept private request, case, reviewer, field order and digest metadata. A scan of those rows found zero matches for the fixture's explicit answer markers, pending tickets or `r1.` tokens. The direct method added no queue. These counts exclude the test log, original desk, evidence and saved drafts. A marker scan cannot prove secrecy or measure SQLite file size.

The [two-inbox handoff](../../docs/handoff.md) carries a decision between separate stores. We ran three analogous schedules through `ReplyInbox` in the same interpreter batches. The sender recovered both dropped acknowledgements. Each request had one recipient commit, including the request followed by a build correction. A correction before delivery left zero commits and one pending request. These three trials have no review fields or saved draft and are excluded from the local table.

## Interrupted workflow node

In a [separate LangGraph trial](../../integrations/langgraph/README.md#what-if-the-worker-exits-just-after-delivery), each worker exited immediately after a successful recipient write and before the workflow node could return. All 15 nodes resumed. Both queues recovered five arrivals with no duplicates. A third design checked the same saved draft and appended after every successful check. It wrote six entries for five requests. Its dependency on the draft differs from the direct reader above.

## Reproduce

Use a local POSIX filesystem from the project root.

```sh
PYTHONPATH=src python3 -m experiments.delivery --details
PYTHONPATH=src python3 -m experiments.delivery --repeats 9
```

The first output including LF had SHA-256 `9596f6dc4916250cc6e607b61b7589c90ff68719842acf9c877b6099c6de23cc` on Python 3.11–3.14. The second adds timings. Each cell is a median in milliseconds on one Mac.

| Python | Direct retry | Application recovery | ReviewDelivery recovery | Entire retry batch |
| --- | ---: | ---: | ---: | ---: |
| 3.11 | 0.193 | 0.456 | 0.529 | 95.930 |
| 3.12 | 0.229 | 0.476 | 0.558 | 115.065 |
| 3.13 | 0.219 | 0.463 | 0.539 | 101.173 |
| 3.14 | 0.213 | 0.459 | 0.547 | 110.067 |

Method order rotates across schedules and repetitions. Each method has 45 retry timings across the five shared lost replies. Queue times include discovery, receipt recovery and acknowledgement, excluding the subsequent fresh read. Direct retries include two appends and three refusals per batch and recover no receipt. The nine full batch times include interpreter startup, all schedules and methods, host changes, handoff, fresh reads, checks and exit. Filesystem caches may be warm. These are clean process exits at commit boundaries. The study covers neither power loss nor remote delivery.
