# Which corrections could a receiving agent see?

A venue reports that a meeting room is closed and then withdraws the report. If a receiver applies both messages in a single transaction, its answer stays supported. Replaying the messages separately produces a conflict and an apparent recovery. If the transaction record is missing, either account is possible.

In **501 of 1,222** paired deliveries, replaying one event at a time changed at least one answer about the receiver's history. The [visibility query](../../src/premisewire/visibility.py) agreed with a direct application log on every recorded verdict and all four questions. A receiver that already keeps that log can answer these questions locally with less data. PremiseWire additionally checks a report against two trusted snapshots and the receiver's transaction boundaries.

## The comparison

We used the [60 synthetic transfer histories](../transfer/cases.json) and the same [453 saved openings and 1,222 remaining orders](../changes/RESULTS.md) as the change query. Fixed readings label the reports. Unclear readings emit no event. Each opening is a nonempty combination of writer prefixes with at least one event still to deliver. We count each legal remaining order once at each opening, preserving each writer's order.

For the paired test, the first two messages become one commit, the next two another and a trailing message, if present, its own commit. We also tried every way to split each order into consecutive commits. An order with `n` messages has `2^(n−1)` choices. The same transaction schedule can occur in multiple orders because writers inside one commit can exchange places.

| Delivery rule | Trials | Commits | Trials with a different answer under single-event replay |
| --- | ---: | ---: | ---: |
| Pairs | 1,222 | 2,155 | 501 |
| Every partition, including pairs | 6,594 | 16,081 | 2,496 |

Each question scores one answer per trial. A missed alert is a yes in the direct log and a no in single-event replay. An extra alert is the converse. A trial can disagree on several questions.

| Question | Pair yes | Pair missed | Pair extra | All yes | All missed | All extra |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Did the verdict change? | 972 | 0 | 26 | 5,995 | 0 | 65 |
| Did a verdict return after changing? | 33 | 0 | 125 | 456 | 0 | 886 |
| Was there a conflict? | 617 | 0 | 18 | 4,632 | 0 | 80 |
| Did a commit change evidence alone? | 643 | 31 | 418 | 4,362 | 44 | 1,884 |

Single-event replay visits every committed endpoint plus additional positions. It preserves every observed change, return and conflict. Evidence-only changes depend on adjacency. For example, in `r3876`, inventory disputes shelf stock and a driver reports carrying the part. The combined commit changes the facts and keeps the visit supported. Inventory first in separate commits makes the answer unknown and then supported again. Both steps change the verdict, so that replay misses the evidence-only change.

## Losing a transaction record

For each partition we hid each internal boundary in turn, keeping the surrounding snapshots and all messages. This produced **9,487** trials with one gap each. The complete history supplied the answer key. Treating the gap as one atomic commit changed at least one answer in **3,706** trials.

| Question | Full log yes | Assumed commit missed | Assumed commit extra | Gap confirmed yes | Gap unknown | Of those unknown, full log yes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Change | 9,082 | 69 | 0 | 9,013 | 474 | 69 |
| Return | 1,127 | 747 | 0 | 380 | 9,107 | 747 |
| Conflict | 7,609 | 80 | 0 | 7,529 | 1,958 | 80 |
| Evidence alone | 7,763 | 2,898 | 278 | 3,920 | 5,567 | 3,843 |

A gap leaves the report incomplete. The query confirmed only findings demonstrated by remaining observations. Every confirmed yes held in the full log. The other answers were unknown. An evidence-only change needs two consecutive confirmed snapshots, so the two sides of a gap alone cannot establish one. These unknowns show the cost of losing a record, including cases where a more detailed analysis might rule out a hidden finding.

## Checks and cost

The [reference application](reference.py) uses a [separate recursive interpreter](../transfer/checkers.py) to rebuild each verdict. A dictionary tracks active assertions by ID. All inputs in these fixed policies feed the selected goal. The application records the verdict and sorted active IDs at the opening and every commit. The experiment checks those values against receipts at every reachable position and uses the standard snapshot digest. It compares the entire expected report with the visibility query, including changes, findings, canonical event IDs and hypothetical interiors.

To check interiors, the reference visits every legal combination of writer prefixes strictly between a group's start and end. It collects the distinct verdicts at those positions. In meeting case `r3268`, open after `desk:1` and deliver `host:1`, `venue:1`, `venue:2`, `venue:3` in pairs. The first pair makes the meeting supported. The second contains the closure and its withdrawal. Its only interior verdict is conflict. Both committed endpoints of that pair have the same verdict and the same active facts. All fixture groups fit the interior enumeration budget.

| Canonical UTF-8 JSON across the 1,222 paired trials | Bytes |
| --- | ---: |
| Input order of event IDs | 44,745 |
| Input commit boundaries with IDs | 107,240 |
| Direct application log | 220,269 |
| Single-event change reports | 1,143,544 |
| Visibility reports | 911,450 |

Each item is measured separately without a trailing newline, compression, transport, storage overhead or the shared policy and snapshots. The direct log assumes trusted, stable event IDs and carries neither snapshot digests nor hypothetical interiors. The change report answers the single-event question. These sizes reflect different outputs.

The trials reuse short histories under deliberately selected groupings. They establish no production error rates or probabilities. A boundary marks when state became available to read. The study cannot establish that a person or agent read it, or that the supplied boundary record is authentic.

## Two SQLite receivers

The [replica test](replicas.py) uses each case once in its original order, starting empty. The sender delivers one message at a time to one receiver and pairs to the other. We drop every first acknowledgment, reopen both databases, retry the same delivery and check the saved events and grouping. All 325 retries returned the original acknowledgment without adding a step. All 105 checks from a penultimate saved digest reproduced the last step.

Both receivers finished with identical snapshot digests and verdicts in all 60 cases. Findings differed in 23 cases, including two verdict changes, nine returns, one conflict and fourteen evidence-only changes. The categories overlap.

| Total across 60 cases | Singles | Pairs |
| --- | ---: | ---: |
| Nonempty receiver commits | 207 | 118 |
| Initial PWD1 delivery bytes | 37,139 | 24,482 |
| Journal checksum bytes | 6,624 | 3,776 |
| Boundary JSON bytes | 8,552 | 5,971 |
| Visibility report bytes | 60,331 | 47,094 |

Delivery sizes exclude retries, replies and transport. Checksums exclude the two arrival numbers per range, SQLite pages and indexes. JSON counts use canonical UTF-8 without a newline. The receiver creates the journal locally. Delivery frames carry no additional journal data.

The [process tests](../../tests/test_visibility_replica.py) also exit a worker after inserting the journal row before commit and after commit before sending the reply. The first leaves the old history. The second leaves one complete new group. Another test publishes a write between reading the event history and fetching the journal using SQLite's write-ahead log.

## Do other implementations agree?

An [application using LangGraph SQLite](../../integrations/langgraph/visibility.md) recovered all 3,377 published decisions in the paired study. An [archived model replay](READINGS.md) checked the separate risk of extracting the wrong evidence before publication.

## Reproduce

Run from the repository root on Python 3.11–3.14. The study runs offline without a model.

```sh
export PYTHONPATH=src
python3 -m experiments.visibility
python3 -m experiments.visibility --details
python3 -m experiments.visibility.replicas
python3 -m experiments.visibility.timing
python3 -m unittest discover -s tests -p test_visibility_study.py
python3 -m unittest discover -s tests -p test_visibility_replica.py
```

The first command after setup prints totals. The detailed JSON adds one row per paired trial with the case, opening, order, both sets of findings, observed verdicts and interior verdict sets. Including the final line feed, it occupies 414,051 bytes with SHA-256 `42f93efd89e8469e1b104a543e9f3ddacf61aa6e977246941f611fc85ca9a2ef`.

The optional [timing run](timing.py) prepares all paired queries, warms up once and rotates method order across four measured sweeps. It reports total nanoseconds per method per sweep and their medians. It checks every result outside the timed call. The direct application rebuilds each view from trusted events. The other calls produce the single-event report, produce the visibility report or verify a supplied visibility report. Measurements exclude setup, JSON serialization and database I/O. They depend on the local machine and runtime.
