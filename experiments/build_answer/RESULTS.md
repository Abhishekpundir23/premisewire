# What did the archive record establish?

For one example, both agents saw three checks pass. The first kept only
the opening and closing snapshots. The second also saw checks 1 and 2
pass while check 3 was still queued. A later poll showing three passes
adds no evidence about the missing sequence.

Ask the first agent whether it saved check 2 before check 3. A joint save
or a later save for check 2 proves the histories differed. Saving check 2
first leaves five possible orders on that side. Three also fit the second
agent's evidence. Even with a complete answer the histories could agree
or differ. An archive missing either number leaves the original finding
intact.

## Three ways to investigate

The [plan](PLAN.md) reused 1,024 synthetic pairs. On 299 the original
comparison was uncertain. At each such pair we tried an unchanged later
snapshot and six alternative records. Three records had both numbers,
one per possible relation. The other three lacked the first, second or
both numbers. Each complete record came from a compatible order of saves.

| Input and method | Trials | Proved same | Proved different | Still uncertain |
| --- | ---: | ---: | ---: | ---: |
| Later copy of the last snapshot | 299 | 0 | 0 | 299 |
| Complete record, local script | 897 | 108 | 564 | 225 |
| Same records, checked handoff | 897 | 108 | 564 | 225 |
| Incomplete record, both methods | 897 | 0 | 0 | 897 |

Across the 267 distinct trusted contexts with an open question, complete
records produced 96 matches, 506 differences and 199 uncertain outcomes.
All 801 incomplete records preserved uncertainty.

**The direct script and the checked handoff tied.** The script has access
to the same trusted observations and archive. The handoff lets another
worker reproduce the answer and check which authorized record it came
from. The receiving worker still needs its own trusted inputs. A later
poll showing the same results cannot recover earlier local saves. A
snapshot taken between saves could supply more evidence.

## Count each possible history pair instead

Answer categories differ in how many full histories they represent.
For the 298 questions with at most six jobs, the [reference](../build_explanation/reference.py)
enumerated every compatible order at each worker and filtered the queried
side by the relative order of the two jobs. Multiplying the two remaining
set sizes counts possible pairs. Their intersection counts equal pairs.

| Actual hidden histories | Possible pairs | Identified correctly | Left uncertain |
| --- | ---: | ---: | ---: |
| Equal | 626 | 108 | 518 |
| Different | 1,061,934 | 593,236 | 468,698 |

No definitive answer contradicted a compatible pair. Among all 1,062,560
pairs, a single six-job example contributed 1,053,675. That case allowed
225 orders at one worker and 4,683 at the other. The 16-job control used
a separate counting recurrence and contributed only to the first table.
The counts use only relative order, ignoring information one might infer
from exact sequence numbers. Neither weighting estimates how often a real
archive lookup will resolve a disagreement.

## Verify the exchange

In Python and Node.js each reader produced and verified the same 1,794
canonical packets, including the original and updated decisions. Each
successful issue or verification used one local lookup. Both readers
refused all 3,887 negative checks per runtime.

* 1,794 fabricated relations with corresponding counts.
* 1,794 replacement archive rows with a changed revision.
* 299 replays against the updated histories, rejected before archive access.

These tests assume a host supplies a trusted grant and record. They do
not establish archive authenticity, availability or review time saved.

Run from the checkout with Python 3.11+ and Node.js 22+. No network,
private captures or model weights are required.

```sh
PYTHONPATH=src python3 -m experiments.build_answer
```

The answer packets totaled 779,620 bytes excluding framing, grants and
other inputs. Their SHA-256 in fixture order, appending one LF to each
packet for hashing, was
`718b19d0c8bb182bde9d16f13870cf770046d456165c124aae8a12aa06c0dd87`.
