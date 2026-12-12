# Recovering an undelivered correction

A test service withdraws a passing result and reports a failure. Its message goes missing while an independent reviewer keeps sending updates. **The receiver still considers the old receipt current until the correction arrives.** Receipt verification establishes consistency with local evidence. A caller that needs fresh decisions also needs a policy for missing or delayed writers.

In this offline exercise, all three delivery strategies recovered the same 69 events. Sending only unconfirmed changes used **5,430 bytes** in both directions, 59.2% less than full binary replay. A simpler append log used **2,083 bytes** with weaker checks. Smaller packets did not produce a clear CPU advantage over full replay.

## Reproduce

Run the [experiment](../experiments/recovery.py) from the repository root. Each command prints JSON with byte counts, timings, the history digest and both receipt checks. The default is three repetitions per strategy, rotating the order each time.

```sh
PYTHONPATH=src python3 experiments/recovery.py
PYTHONPATH=src python3 experiments/recovery.py --rounds 2 --batch 16
PYTHONPATH=src python3 experiments/recovery.py --rounds 1 --batch 1
```

## Fault schedule

Each trial starts with three fresh SQLite files. Two senders own one writer apiece. One receiver merges both streams. The test schedules independent writes in a fixed order, with no network or parallel threads.

1. Deliver the passing CI report twice. Both copies get acknowledgments. The sender advances once. Deliver review approval and record the supported release receipt.
2. Each writer adds a batch of unrelated telemetry per round. Lose the first CI batch's acknowledgment after the receiver commits it. Reopen all three databases, regenerate the exact frame from sender state and resend it.
3. Withdraw `ci:1` and assert a failing test. Count the outgoing correction but drop it before delivery. The reviewer independently sends another telemetry event. Reopen all replicas and verify the reviewer advanced while the correction is absent.
4. Retry the correction. Reopen all replicas once more. Verify the original receipt is stale and the decision is refuted. In both 69-event cases, `ci:1` disappears from active support and `ci:35` appears as contrary evidence.

Every run checks the merged event set and digest against the union of both sender logs. Retries must regenerate the original frame bytes from disk. Every sender must report no pending traffic at the final reopen. Both 69-event schedules converged on `eec271a9078c1660455a7e7890bef0433bf9bcb0c077e0b75e069528f492e56b` across all methods and repetitions.

## Measurements

**Forward** includes dropped frames, duplicates and retries. **Repeated** is the portion of forward bytes spent on the second copy and two retries. **Reverse** includes every acknowledgment emitted, even the lost one. The dropped correction produced no acknowledgment. Total bytes equal forward plus reverse. The experiment excludes shared policy setup, network headers, timeouts and local database traffic.

| Rounds × batch per writer | Strategy | Frames / ACKs | Forward B | Repeated B | Reverse B | Total B | CPU ms | Wall ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 × 4 | PWB1 delta | 23 / 22 | 4,726 | 512 | 704 | 5,430 | 66.91 | 326.11 |
| 8 × 4 | PWB1 full | 23 / 22 | 12,593 | 1,242 | 704 | 13,297 | 67.19 | 323.45 |
| 8 × 4 | Lean append | 23 / 22 | 2,039 | 181 | 44 | 2,083 | 56.74 | 284.32 |
| 2 × 16 | PWB1 delta | 11 / 10 | 3,496 | 794 | 320 | 3,816 | 49.53 | 235.84 |
| 2 × 16 | PWB1 full | 11 / 10 | 6,613 | 1,524 | 320 | 6,933 | 49.33 | 234.00 |
| 2 × 16 | Lean append | 11 / 10 | 2,261 | 463 | 20 | 2,281 | 45.44 | 219.13 |
| 1 × 1 | PWB1 delta | 9 / 8 | 1,299 | 443 | 256 | 1,555 | 13.11 | 65.12 |
| 1 × 1 | PWB1 full | 9 / 8 | 1,298 | 438 | 256 | 1,554 | 12.86 | 64.41 |
| 1 × 1 | Lean append | 9 / 8 | 306 | 112 | 16 | 322 | 11.29 | 56.40 |

The local run used macOS arm64, Python 3.12.13 and SQLite 3.53.4. Times are independent medians of process CPU and elapsed wall time for a complete trial, including database initialization, recording, simulated delivery, verification and reopens. They vary with hardware, filesystem and load. No process was killed mid-transaction.

## What each strategy buys

**PWB1 delta** sends the suffix after each sender's last confirmed checkpoint. **PWB1 full** calls `prepare(peer, full=True)` for each new offer, replaying that sender's entire log. Both retry the pending offer with ordinary `prepare(peer)`. Each frame includes a 20-byte PWD1 delivery envelope. Both paths use the same 32-byte acknowledgment over the exact envelope and payload, issued after commit. Both assume the host associates messages with the correct peer.

**Lean append** is a trusted, fixed-policy baseline confined to this experiment. It encodes a five-byte writer, starting offset and count header. Every row carries a four-byte operation and length pair plus the same UTF-8 evidence. The receiver reconstructs event identities and predecessor hashes with the shared policy, checks duplicates and stores the rows transactionally. The sender persists a two-byte sequence acknowledgment as an integer.

The lean format omits the policy fingerprint, prior prefix hash, final digest and unique delivery ID. It assumes a single writer per sender and a single peer. An acknowledgment only identifies a sequence number. It cannot distinguish two offers ending at that number, nor can it establish that peers agree on their earlier history. The benchmark's final comparison uses both sender logs as a test oracle. A deployed lean receiver would lack that cross-check.

Larger batches reduced PWB1 framing overhead but increased the amount retried after the lost acknowledgment. The lean transfer actually grew with larger batches. In the seven-event trial a 32-byte prefix occasionally cost more than simply replaying the short history. Choose batch size and delivery guarantees against the expected failure pattern.
