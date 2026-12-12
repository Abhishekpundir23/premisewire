# PremiseWire roadmap

The product question is whether a team can keep multiple assistants in agreement as evidence changes, with less effort than it spends reconciling separate logs. The research question is whether reusable reasoning operations let small models delegate precise decisions to a reliable shared representation.

## What works in 0.3.0

- A writer can send the same history from Python or Node.js in JSON or PWB1 binary. A Python replica can check and merge an incremental transfer atomically.
- The engine can show why a goal holds, identify unresolved inputs and evaluate every individual withdrawal without modifying the record. MCP clients can inspect a bounded summary.
- The [model control](experiments/paired.md) found no verdict advantage over a hand-written release checker. The [transport study](docs/transport-results.md) shows where compact messages help and where cursor traffic overwhelms the gains.
- The [pilot](docs/pilot.md) is a proposed experiment. No buyer data or revenue is represented in these results.

## Completed experiment

### 1. Correctness through interruptions

The [recovery experiment](docs/recovery-results.md) converged on the same 69 events after a dropped correction, duplicate delivery, lost acknowledgment, process state reload and an independent update. Acknowledged deltas used 5,430 bytes against 13,297 for full replay and 2,083 for a trusted append stream with weaker guarantees. The seven-event case showed no saving over full replay. Keep the acknowledgment cache for repeated updates and retain plain PWB1 for one-off transfers.

Separate tests cover concurrent receivers, an interrupted SQLite transaction, a crash after commit, stale replies after a receiver reset and a new write during a retry. A receiver can require a known source checkpoint before reading. An unannounced correction remains invisible until received. The next deployment test should evaluate how real clients advertise progress and flag unavailable writers.

## Next engineering experiments

### 2. Ask for the most useful evidence

Use the withdrawal and resolution analyses to propose the next observation a reviewer should investigate. Show the concrete decision difference for competing answers. Include a case where no individual claim is decisive but several together are. Compare against querying every missing input and a simple dependency-order baseline. Count unnecessary questions, missed decisive conflicts and unresolved goals. Do not promote a hypothetical answer into an observed fact.

### 3. Test transfer to new policies

Freeze examples and scoring before comparing models. Hold out entire policies and new report types, including inconclusive observations, conflicting sources and corrections to a specific prior ID. Allow abstention. Compare direct prompting, structured extraction with a conventional checker and PremiseWire using the same extracted observations. Report invalid answers and false approvals, labels per unique observation, inference calls, token counts and latency. Publish reproducible fixtures and negative results with the measurements.

### 4. Validate a paid pilot

Measure a single real workflow in read-only mode with permission. Establish baseline review time and correction errors before adapting the software. A buyer's willingness to fund continuation is a separate measure from model accuracy. Keep any deployment, purchases, distribution terms, outreach and data handling subject to explicit authorization.
