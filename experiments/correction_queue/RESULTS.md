# A retry or a second conversation?

Two people can ask the same question and choose the same answer. If a worker crashes just after saving one reply, the host must distinguish its retry from the other conversation. In the [planned simulation](PLAN.md), **576 valid final deliveries** represented **192 conversations**. The SQLite queue recorded one decision per conversation. Repeating a successful delivery returned its original sequence number.

## What made the difference

| Policy after verifying the answer | Entries | Missing | Extra |
| --- | ---: | ---: | ---: |
| Record each unwrapped reply | 576 | 0 | 384 |
| Check the route and record each reply | 576 | 0 | 384 |
| Remember IDs per worker until restart | 480 | 0 | 288 |
| Share a persistent set of inner reply bytes | 96 | 96 | 0 |
| Share a persistent set of conversation IDs | 192 | 0 | 0 |
| Use the SQLite queue | 192 | 0 | 0 |

The two set policies assume perfect atomic storage. A shared set of conversation IDs sufficed for counting final answers. The queue implements that constraint and retains the original menu, expansion, final choice and sequence across restarts. It can distinguish an exact retry from a conflicting choice. A conversation ID must be fresh for each new question and stable for its retries.

These are constructed cases of identical replies and repeated deliveries. The rates do not estimate the frequency of real incidents. The first two policies model applications that add a review on every successful verification. The verifier itself writes nothing.

## Crossed conversations and stale answers

All 192 final replies routed to the wrong conversation passed the unwrapped check. Each pair deliberately shared a byte-identical inner reply and an identical trusted choice. The routing check and queue rejected all 192 switched envelopes. A separate test after scoring also switched 64 Show all packets. No destination advanced. The host supplied the expected conversation, stage and action independently. The envelope cannot authenticate any of them.

Both the underlying verifier and the queue refused all **1,152 stale final deliveries**. For each conversation we tried revocation, a new grant generation and a corrected journal, before and after recording the original answer. A refusal after recording leaves the prior entry intact. All 64 early final answers and 192 later conflicting choices failed. Repeating Show all before or after the final choice returned no sequence and never reset a decision.

We used 96 pairs across the [same 32 synthetic histories](../correction_expansion/cases.json), covering a short menu, a full menu and an expanded menu. Each worker followed a fixed delivery schedule. The [separate process tests](../../tests/test_correction_queue_process.py) synchronized independent workers, raced conflicting actions, renewed permission during lock contention and stopped workers immediately before and after SQLite commits at both stages. An uncommitted write disappeared on reopen. A committed retry recovered the original outcome without a second write.

## Cost of keeping the route

For the 192 final answers and 64 Show all actions, first transmissions totaled 35,334 bytes for replies alone and 60,998 with routing. That adds 25,664 bytes, **100.25 bytes per action** on average with nine-character conversation IDs. Including original menus gives 73,030 and 98,694 bytes respectively. This excludes retries, transport and authentication. An independent calculation from the histories reproduced the policy and byte counts.

SQLite retained 37,696 menu bytes, 8,704 bytes of Show all actions and 12,996 local display bytes. Those 59,396 bytes exclude IDs, final selections, sequences, indexes and database overhead. With SQLite 3.53.4 and 4,096-byte pages, the local file grew from 20,480 to 102,400 bytes. Allocation depends on SQLite and the filesystem. This excludes transient files and the host's original journal.

One durable record in a trusted local database is the limit of this result. Multiple consumers can still perform a later action twice. The host must manage authentication, grant changes, database continuity, retention and any external effects. See the [integration guide](../../docs/correction-queue.md).

## Reproduce

Use Python 3.11+ from the checkout. Node.js 22+ enables the independent submission peer.

```sh
export PYTHONPATH=src
python3 -m experiments.correction_queue --storage
python3 -m unittest discover -s tests -p 'test_correction_queue*.py'
python3 -m unittest discover -s tests -p 'test_correction_submission*.py'
node --test integrations/node/correction-submission.test.mjs
```

Omit `--storage` to compare deterministic results across machines. The [scorer](study.py) includes the earlier study fingerprint and hashes the plan, evaluation code, Python queue and both routing implementations. The local fingerprint before scoring on 27 December 2026 was `99b146f8e4cad6741b219aba083a252266ec15d080ff78c87607b11dc38aa08f`. The materials are published together.
