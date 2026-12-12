# PremiseWire roadmap

The product question is whether a team can keep multiple assistants in agreement as evidence changes, with less effort than it spends reconciling separate logs. The research question is whether reusable reasoning operations let small models delegate precise decisions to a reliable shared representation.

## What works in 0.2.0

- A writer can send the same history from Python or Node.js in JSON or PWB1 binary. A Python replica can check and merge an incremental transfer atomically.
- The engine can show why a goal holds, identify unresolved inputs and evaluate every individual withdrawal without modifying the record. MCP clients can inspect a bounded summary.
- The [model control](experiments/paired.md) found no verdict advantage over a hand-written release checker. The [transport study](docs/transport-results.md) shows where compact messages help and where cursor traffic overwhelms the gains.
- The [pilot](docs/pilot.md) is a proposed experiment. No buyer data or revenue is represented in these results.

## Next engineering experiments

### 1. Correctness through interruptions

Exercise an end-to-end handoff with independent producers and a durable receiver. Inject duplicate deliveries, sender restarts, a lost acknowledgment, a missed correction and an independent concurrent writer. Show convergence to the same history as the uninterrupted reference once missing data is supplied. Reject incompatible histories without partial updates. Report bidirectional bytes, including retries and checkpoints, and compare full resync, acknowledged deltas and an ordinary append log. Record communication costs separately from CPU time.

**Decision criterion.** Preserve every valid correction after recovery, report any divergent writer explicitly and avoid unnecessary full-history transfers when a common checkpoint exists. Keep the existing v1 reader compatible. If acknowledgment caching saves little, prefer the simpler implementation.

### 2. Ask for the most useful evidence

Use the withdrawal and resolution analyses to propose the next observation a reviewer should investigate. Show the concrete decision difference for competing answers. Include a case where no individual claim is decisive but several together are. Compare against querying every missing input and a simple dependency-order baseline. Count unnecessary questions, missed decisive conflicts and unresolved goals. Do not promote a hypothetical answer into an observed fact.

### 3. Test transfer to new policies

Freeze examples and scoring before comparing models. Hold out entire policies and new report types, including inconclusive observations, conflicting sources and corrections to a specific prior ID. Allow abstention. Compare direct prompting, structured extraction with a conventional checker and PremiseWire using the same extracted observations. Report invalid answers and false approvals, labels per unique observation, inference calls, token counts and latency. Publish reproducible fixtures and negative results with the measurements.

### 4. Validate a paid pilot

Measure a single real workflow in read-only mode with permission. Establish baseline review time and correction errors before adapting the software. A buyer's willingness to fund continuation is a separate measure from model accuracy. Keep any deployment, purchases, distribution terms, outreach and data handling subject to explicit authorization.
