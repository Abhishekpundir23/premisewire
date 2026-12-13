# Is checking twice enough?

**The last read can still go stale.** In 25 scripted schedules, two reads before a separate write let through two obsolete reviews and one decision missing required evidence. Comparing the full revision at commit prevented all three but retried six valid decisions unnecessarily. PremiseWire and a fixed SQL transaction made identical decisions with no needless retries. Both accepted at the same database that publishes corrections.

The benefit comes from the transaction boundary. The SQL control demonstrates that an application can implement the same rule without the language. The [acceptance protocol](acceptance.md) offers a reusable review format, a historical archive and a cross-language verifier. This experiment cannot tell us whether those features reduce integration cost for a customer.

## Reproduce it

```sh
PYTHONPATH=src python3 -m experiments.acceptance --details > acceptance-study.json
PYTHONPATH=src python3 -m experiments.acceptance --timing
PYTHONPATH=src python3 -m examples.acceptance_demo > acceptance.html
```

The [study](../experiments/acceptance.py) runs locally on synthetic histories. [Tests](../tests/test_acceptance_study.py) check prescribed outcomes, publication order, retries and archive behavior. The offline demo uses the separate release example to let you move a build result, guide edit or outage across the last read and write.

## What changed before the commit?

The reviewed decision requires an active build pass and signature. Five changes test distinct reasons to reconsider it. A build may lose support, replace a pass with another pass under a different citation, change unrelated documentation, add a note from the same writer, or become unavailable. Each event can arrive before the first read, between two reads, or after the last read but before the write. A later restoration follows each outage.

Ten more schedules include a clean run, two restorations during the decision window, an unreachable service, a repeated submission, dropped decision responses, lost archive acknowledgements and corrections after acceptance. The 25 cases include 16 eligible at their initial decision point and three more that become eligible after restoration. In six the original evidence stays stale. Each method gets its own fresh database files.

| Method | Total writes | Stale | Blocked | Eligible cases missed | Decision retries | Needless retries | Logical exchanges |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One read followed by a write | 23 | 4 | 2 | 2 | 6 | 2 | 88 |
| Two reads followed by a write | 21 | 2 | 1 | 1 | 6 | 1 | 117 |
| Read and compare revision at commit | 19 | 0 | 0 | 0 | 18 | 6 | 108 |
| Fixed SQL transaction | 19 | 0 | 0 | 0 | 6 | 0 | 53 |
| PremiseWire authority | 19 | 0 | 0 | 0 | 6 | 0 | 53 |

A database trigger captures the actual publication revision at every decision write. The test compares that state with handwritten labels even when an application based its decision on an older read. Either losing support or changing the cited evidence invalidates the earlier review. A blocked write during an outage consumes the request ID, preventing a valid write after restoration. Total writes therefore include mistakes. A miss is an eligible case without a valid write by the end of its schedule.

- **Detached reads.** The application reads a view and uses it later. The two-read method uses only the second view. The last gap remains open even with a second query.
- **Conditional write.** Under the writer lock, reject a changed revision and retry with a fresh read before any further publication. All 12 revision conflicts were resolved on that retry. Six delayed eligible reviews, including two guide changes, two same-writer notes and two already-restored inputs. The other six saw obsolete or unavailable evidence.
- **Fixed SQL.** The application reads under the same lock as insertion. Its independent rule knows which two writers and active observation IDs matter for this workflow. It uses a fixed decision table and a pair of request ID and revision for archival.
- **PremiseWire.** The authority checks the bound reply and linked receipt under the same lock as the completion and archive queue insertion. Unrelated activity can change the accepted revision without invalidating the reply. The archive later replays the record against trusted historical inputs.

Decision retries count actual further attempts after a failed exchange, lost response, blocked outcome or revision conflict. A needless retry follows a hold or conflict when the decision was already eligible at commit time. The deliberate duplicate submission is counted separately. Every method additionally retried two archive deliveries. A logical exchange is one remote read, one submission or one archive call with its response, including failed or dropped exchanges. Queue scans, evidence lookup and confirmation writes are local in this model. There is no simulated network latency.

| Method | Reads | Submissions | Archive calls |
| --- | ---: | ---: | ---: |
| One read | 32 | 31 | 25 |
| Two reads | 63 | 31 | 23 |
| Conditional write | 44 | 43 | 21 |
| Fixed SQL | 0 | 32 | 21 |
| PremiseWire | 0 | 32 | 21 |

An unreachable first exchange prevents a submission in methods that read first. Invalid decisions in the first two methods also generated extra archive traffic. A zero in the reads column means the submission includes the check at the authority.

## Recovery and cost

Every committed decision reached the archive exactly once in these schedules, including the erroneous ones from detached reads. Every method recovered three valid past acceptances that lost support before archival. No requests remained in the archive queue. A clean archive cannot repair a bad original decision.

On a local Python 3.12 run, median recovery after a correction and lost acknowledgement took **1.10 ms** for PremiseWire and **0.33 ms** for the SQL recovery path shared by the four controls. Each median covers nine fresh cases, from looking up the open record through resubmission, duplicate detection and durable confirmation. The SQL path checks its fixed observation IDs against in-memory history. PremiseWire retrieves the accepted revision, parses and replays three network documents and verifies the full record and acknowledgement. The test excludes initial decisions, the first archive write, time offline and transport. These samples are specific to this machine and workload.

[Independent process tests](../tests/test_acceptance_process.py) interrupt workers immediately before and after the authority, archive and confirmation commits. Other tests race duplicate workers with relevant and unrelated updates and audit actual database writes. [Interoperability tests](../tests/test_acceptance_node.py) compare Python and Node.js on valid records, changed histories, missing evidence and malformed inputs.

## What remains open

This measures authority-local acceptance with a cooperating archive. An unreported upstream correction, an independent service making a new decision, a lost database or a later external action falls outside the transaction. Historical verification requires trusted replay inputs and peer authentication. The next [experiment](../ROADMAP.md) asks whether a receiving agent can use the historical result without mistaking it for current evidence.
