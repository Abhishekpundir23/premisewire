# Verify many explanations against one build

A receiver has 256 review messages about the same build. Only 192 have permission and a matching selection. Verifying each packet separately checked the history 192 times. Verifying the queue checked it once. Both readers returned the same 256 packets in the requested order.

## Reproduce the comparison

Run from the checkout with Python 3.11 or later. No network, model or customer data is required.

```sh
PYTHONPATH=src python3 -m experiments.cause_queue --details > cause-queue.json
PYTHONPATH=src python3 -m experiments.cause_queue --measure --trials 3 > cause-queue-cost.json
```

The detailed output including the final LF has SHA-256 `57ff59b8cfddca96c777cf3ccae28575d8edda74418de5c4373eee8b0d331b43`. Omit `--details` for the counts alone. Timing and memory results vary. Use `--measure --smoke --trials 1` for a short check.

## What the receiver checked

The synthetic history has 12 observations. It starts with two passes and a failure. After a gap it resumes with alternating results and ends with two failures. Each attempt uses fresh job IDs. A 16-note pattern repeats under fresh public IDs, with four reviewers per ID. Each reviewer has a separate grant, confirmation, original receipt and prior display. Two reviewers have identical notes and events, so the receiver must distinguish them by reviewer identity.

The 1, 16 and 64 row queues are prefixes of the largest one. Those rows recur in the table. The last line separately checks just the 64 withheld notes against an unreadable feed.

| Notes | Eligible | Individual history checks | Shared history checks | Individual bytes | Shared bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 1 | 1 | 217 | 219 |
| 16 | 12 | 12 | 1 | 2,979 | 2,996 |
| 64 | 48 | 48 | 1 | 11,916 | 11,981 |
| 256 | 192 | 192 | 1 | 47,664 | 47,921 |
| 64 withheld | 0 | 0 | 0 | 10,080 | 10,145 |

The [study](./__init__.py) counts actual receiver calls to the feed checker `recheck._checked` in a separate instrumented run. The individual reader accepts one canonical [v1 packet](../../docs/review-cause.md) at a time. The shared reader accepts a single ordered JSON array containing those packets unchanged. For `n` packets the array adds exactly `n + 1` bytes for the two brackets and the commas. The byte counts cover uncompressed canonical UTF-8 JSON without a trailing newline. They exclude transport framing, the 10,083-byte local feed and private host records.

A third method computes attention and the first event directly from trusted local job records. It checks no incoming history and transfers zero bytes. It applies each note's permission and selection before using job evidence. It reuses selected job values for a common baseline and selection. All three methods agreed on the events and attention labels. The two verifiers also matched the complete packet bytes from the [job reference](../review_cause/__init__.py). The local method shares the reference's event calculation and cannot establish that another agent supplied the right message.

In the largest queue, 208 notes were new, 32 remained open and 16 were clear. The first events included 112 field changes, 16 losses of evidence, 16 restorations, 48 access or confirmation changes and 16 initial withheld comparisons.

Six invalid deliveries failed as a unit. The controls removed a row, repeated a packet in another slot, swapped the two reviewers with identical events, substituted a packet from an earlier publication, withdrew the last grant and reassigned the last note. After the withdrawal a newly computed valid queue preserved all 255 neighboring packets. Keep queues with several reviewers private to the trusted host. Deliver only the permitted result to each reviewer.

## Local verification cost

These measurements come from one run on Python 3.12.13. Each time is the median wall time for a full queue over three trials after one warm-up. Method order rotated between trials.

| Notes | Individual ms | Shared ms | Local jobs ms | Individual peak bytes | Shared peak bytes | Local jobs peak bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.582 | 1.546 | 0.012 | 83,109 | 82,501 | 4,824 |
| 16 | 18.734 | 1.824 | 0.055 | 164,372 | 96,212 | 19,064 |
| 64 | 74.351 | 2.644 | 0.094 | 327,085 | 141,052 | 36,368 |
| 256 | 307.952 | 5.872 | 0.258 | 526,155 | 405,508 | 105,552 |

The timed region includes receiver calculations with inputs in memory. It excludes message generation, input preparation, file access and comparison to the reference. Each method retains all its results until the queue is complete. The peak for each method comes from one separate run under `tracemalloc` after garbage collection. It counts peak traced Python allocations during the call, including its returned results. Prebuilt inputs and process resident memory are outside that measurement.

For a single message both readers checked one history and ran in similar time. For 256 messages on this workload, sharing the history took about 1/52 of the individual verification time and cost 257 extra bytes. Use the shared reader when a host already has multiple messages about the same publication and wants all of them checked together. If it needs only a local answer from trusted job records, the direct method avoided both transmission and verification. The experiment excludes queueing delay, retries, host authentication and the cost of distributing trusted histories. It gives no production latency or customer time estimate.
