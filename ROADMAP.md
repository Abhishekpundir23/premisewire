# PremiseWire roadmap

The product question is whether a team can keep multiple assistants in agreement as evidence changes, with less effort than it spends reconciling separate logs. The research question is whether reusable reasoning operations let small models delegate precise decisions to a reliable shared representation.

## What works in 0.5.0

- A writer can send the same history from Python or Node.js in JSON or PWB1 binary. A Python replica can check and merge an incremental transfer atomically.
- The engine can show why a goal holds, identify unresolved inputs and evaluate every individual withdrawal without modifying the record. MCP clients can inspect a bounded summary.
- A reviewer can [inspect draft reports](docs/review.md), defer uncertain readings, see which edits change a verdict together and share the outcome with a read-only agent. Drafts stay outside committed history.
- The [model control](experiments/paired.md) found no verdict advantage over a hand-written release checker. The [transport study](docs/transport-results.md) shows where compact messages help and where cursor traffic overwhelms the gains.
- The [pilot](docs/pilot.md) is a proposed experiment. No buyer data or revenue is represented in these results.

## Completed experiments

### 1. Correctness through interruptions

The [recovery experiment](docs/recovery-results.md) converged on the same 69 events after a dropped correction, duplicate delivery, lost acknowledgment, process state reload and an independent update. Acknowledged deltas used 5,430 bytes against 13,297 for full replay and 2,083 for a trusted append stream with weaker guarantees. The seven-event case showed no saving over full replay. Keep the acknowledgment cache for repeated updates and retain plain PWB1 for one-off transfers.

Separate tests cover concurrent receivers, an interrupted SQLite transaction, a crash after commit, stale replies after a receiver reset and a new write during a retry. A receiver can require a known source checkpoint before reading. An unannounced correction remains invisible until received. The next deployment test should evaluate how real clients advertise progress and flag unavailable writers.

### 2. Ask for the most useful evidence

Studio, Python, the CLI and MCP now suggest a next question with a concrete example of how the answer changes a decision. The [delivery sample](src/premisewire/samples/delivery.pw) shows a case where no single answer suffices. A correction reopens the decision, and an unavailable source changes what to ask next.

Across [405 synthetic reviews](docs/questions-results.md), adaptive questioning matched full replay with 945 questions against 1,620 for all open inputs, 1,035 for dependency order and 963 for the best fixed order. Asking only about missing inputs missed 33 decisive disputes. The strongest fixed baseline narrowed the improvement to 1.9%. Measure real response costs, answer frequencies and time to resolve a conflict before claiming economic savings.

### 3. Test transfer to new policies

The [frozen transfer study](experiments/transfer/RESULTS.md) covered 60 new reviews, 227 distinct reports and two local Qwen3 sizes. Both checkers agreed in all 240 comparisons. In the primary 1.7B run, extraction and rules got 30 verdicts right against 15 direct. Twelve of those 30 masked at least one label error. Merely moving the answer choices changed all 60 direct decisions. Shared mistakes survived agreement checks. Keep free-text interpretations provisional.

### 4. Review proposed observations before committing them

In [64 synthetic reviews](docs/review-results.md) adaptive inspection used 144 checks against 256 for full review. It matched every verdict while leaving 56 mistaken readings unchecked. With one writer unavailable, 112 of 208 reviews remained unresolved even after every available answer. In the [archived transfer cases](docs/review-transfer.md), checking withdrawal targets as well used 192 of 227 reports per model run. Perfect replies recovered the reference verdicts. This establishes an inspection count under fixed assumptions. Time savings and real reviewer errors remain unmeasured.

## Next engineering experiments

### 5. Trace a stale recommendation across CI reruns

Test the [release pilot](docs/pilot.md) on versioned offline snapshots from this project and synthetic cases. Compare an earlier recommendation with a later attempt of the same run. Distinguish a changed job outcome, a still-running job, an unchanged verdict backed by different evidence, and an unrelated commit or workflow. Refuse ambiguous matches. Report the exact jobs to revisit and keep the snapshots separate. Compare against checking only the final run result and a simple job-by-job comparison before claiming added value.

### 6. Validate a paid pilot

Measure a single real workflow in read-only mode with permission. Establish baseline review time and correction errors before adapting the software. A buyer's willingness to fund continuation is a separate measure from model accuracy. Keep any deployment, purchases, distribution terms, outreach and data handling subject to explicit authorization.
