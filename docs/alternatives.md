# Where PremiseWire might earn a place

A release owner already has a CI dashboard. The useful question is whether one assistant can pass a correction to another after a pause, preserve which evidence the reviewer saw, and keep the actual answers out of draft state. The first buyer to test is a team that already runs several assistants against the same build. The practical alternative is a small check added to its current workflow.

## What teams can already use

| Existing option | What it already covers | What we would have to demonstrate |
| --- | --- | --- |
| [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) | Required status checks and dismissal of stale approvals after changes to a diff | Show a missed failure and a later recovery in a reviewer's own interval. A [workflow rerun](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs) can reuse the same commit. |
| [CodeRabbit Explain](https://docs.coderabbit.ai/explain) | A structured review of a pull request and a merge control that refuses stale review artifacts | Demonstrate value across separate workers and reviewer histories beyond a single review surface. CodeRabbit already has the workflow integration a reviewer expects. |
| [Open Policy Agent](https://www.openpolicyagent.org/docs) | Declarative Rego rules over structured data with policy decisions separated from enforcement | Measure what it costs to verify changing inputs, deliver an answer and withdraw it across two services. |
| [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) | Checkpoints, interrupted workflows and recovery of application state | Show that an independent receiving service can verify a draft more cheaply than maintaining the team's own check. LangGraph can host either approach. |
| [Zep facts](https://help.getzep.com/v4/facts) | Timestamped relationships and inferred validity intervals | Demonstrate a need for replay of specific job records and permission checks, alongside memory. |
| [Skyflow tokenization](https://docs.skyflow.com/docs/tokenization) | Replacing sensitive data with tokens | Demonstrate the extra value of tying a historical field to an exact current ticket queue. Keeping values out of the model is already an established approach. |
| [Amazon Bedrock Automated Reasoning](https://docs.aws.amazon.com/bedrock/latest/userguide/automated-reasoning-checks-concepts.html) | Formal checks against a policy built from rules and variables | Demonstrate value in the changing evidence and delivery history of a review. Checking a claim against rules is established. |

[Agent2Agent](https://a2a-protocol.org/latest/specification/) covers exchanges of messages, tasks and artifacts. [MCP tools](https://modelcontextprotocol.io/specification/latest/server/tools) let clients call capabilities supplied by a server. PremiseWire has a local [MCP review tool](review-tool.md). The [official Python SDK replay](../integrations/a2a/README.md) verified a completed task containing a single structured review offer. The [two-desk study](../experiments/exchange/RESULTS.md) found identical decisions using plain JSON and an A2A artifact. The wrapper added 132 bytes per offer. Neither test covers network discovery or interoperability with a deployed third party.

## Evidence and counterexamples

The [LangGraph rehearsal](../integrations/langgraph/README.md) tested four application designs inside the same running framework. Across 19 cases, rechecking literal values and resolving references both prevented wrong reports. Only the latter rejected the prior queue when visible answers stayed the same. The literal drafts carried 34 explicit cells in checkpointed state, the references zero. The template delivered every available report without carrying a draft. A team with a fixed dashboard should try the template first.

The [queue experiment](../experiments/cause_queue/RESULTS.md) found that a local calculation from trusted jobs was faster than verifying an incoming queue. An earlier [SQLite comparison](../experiments/tracked/RESULTS.md) tied the tracked store on invalid writes. These results rule out a blanket claim of better speed or correctness than a conventional application. The other products above were assessed from their documentation. We have no comparative measurements of their failure rates, latency or price.

A [versioned SQLite handle table](../experiments/restart/RESULTS.md) matched the reference reader on all 19 cases after process restart. Both used the same fresh review authority. The lookup wrote 767 bytes of drafts against 1,487 for references, excluding its registry. A [durable LangGraph replay](../integrations/langgraph/README.md) counted 36 stored answer occurrences for the five unavailable reports after checked copies withheld delivery. The equivalent reference drafts left no explicit answers. For a team that already shares a mapping table, shorter handles may be preferable.

An [application outbox](../experiments/delivery/RESULTS.md) recovered the same five lost replies as the local delivery coordinator and was slightly faster in this test. A [concurrent change](../experiments/delivery/contention.md) exposed a cost of keeping a single write transaction open across a file read. Three changes had to wait for the outbox. All three committed during the read with PremiseWire, preventing the pending arrival. A team can implement this ordering in its own application. The commercial question is how much maintenance a shared implementation saves.

A [LangGraph process exit test](../integrations/langgraph/README.md#what-if-the-worker-exits-just-after-delivery) interrupted 15 workers after their separate inbox writes. All nodes resumed. An unconditional append repeated one write on retry. The application outbox and PremiseWire both prevented that duplicate. This is a reason to make the receiving operation safe to repeat when using a workflow engine.

A [live producer check](review-exchange.md) matters when the recipient must honor a remote change before its own copy updates. In 30 scripted reads, the recipient alone returned ten reports after the producer changed. Checking both desks still let one through and also withheld three reports while the desks agreed. A local lookup remains a better fit when the recipient alone decides access.

## When two passes hide a failure

GitHub [preserves the commit on a rerun](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs) and [lists jobs by attempt](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt). An application can store the reviewer's starting attempt and decisive job IDs, fetch subsequent attempts and compare outcomes. A team investigating individual flaky tests can also use [Codecov Test Analytics](https://docs.codecov.com/docs/test-analytics), which reports test failures and known flakes from JUnit data.

A useful comparison starts with that direct application check. A reader with only the first and last verdicts cannot distinguish the [matched histories](../experiments/interval/RESULTS.md). A reader with all the records can. Our [interval reader](review-interval.md) adds a reusable way for a separate Python or Node.js consumer to check which recorded observations belong to the handoff, preserve explicit gaps and separate a current pass from continued validity of a citation. It depends on the collector tracking outages, a trusted checkpoint and independent access decisions.

Try the direct check first if one service owns the entire review. For two independently maintained services, measure integration time, missed corrections and the cost of changing both implementations when a review rule changes. The local comparison uses synthetic jobs. It gives no performance or coverage estimate for GitHub, Codecov or CodeRabbit.

## Can an existing rules engine reach the same conclusions?

Yes. Our [local Rego comparison](../integrations/opa/README.md) matched all four answers across 72 synthetic histories, including unknown and conflicting answers. The application supplied three verified facts to Rego. In the [handoff experiment](../experiments/contracts/RESULTS.md) an application using Rego on both sides caught the same expired deliveries as two Wire readers. Both needed a final permission check at use.

A team migrating between engines can [test a proposed pair](review-contract.md) and exchange a receipt for one actual review. This detected a rule mismatch in six deliberate mixed rollouts. Two copies of either rule agreed with each other. Keeping two policies in sync adds maintenance, and the local command-line timings include OPA process startup. This first comparison leaves the cost of a running service open.

OPA also [compiles Rego to WebAssembly](https://www.openpolicyagent.org/docs/wasm). For a small, fixed input domain we tested [a 429-byte decision table](../experiments/tables/RESULTS.md). It lets another service inspect all possible answers, [review the exact changes](decision-table.md) and check a receipt using only the table and local evidence. The direct trusted application was faster. A [second benchmark](../experiments/tables/RESULTS.md#keep-opa-running) compares the same evidence checks against a running local OPA service. Integration effort, concurrent workloads and an embedded evaluator remain open comparisons.

## Can we just compare two policies on the latest jobs?

In the [saved review study](../experiments/rollout/RESULTS.md), this shortcut missed 177 of 243 required checks when the job history also changed. A direct application comparing the original and current answers caught every change and ran faster than either verified reader. The [rollout report](rollout.md) adds an independent way for another service to verify the evidence, selected questions and fresh receipts. The number of notes reopened in the simulation gives no estimate of reviewer minutes saved in a live workflow.

## Would a small local queue do the same job?

For a single trusted application, yes. In the [five-decision experiment](../experiments/ledger/RESULTS.md), a plain SQLite implementation and the verified receiver each recovered the same 792 pending reviews over 1,152 synthetic checks. The local application took 106 ms across the workload against 425 ms for the receiver. A comparison with the last reviewed answers alone missed 120 checks. The reason to consider the [ledger](review-ledger.md) is the need to check a second worker's evidence, authority and retries independently. Measure whether maintaining those checks in the team's own system costs more than integration.

## What if a worker already keeps the history?

In the [offline comparison](../experiments/catchup/RESULTS.md), trusted replay, separate verified updates and one verified catch-up all recovered the same 486 required reviews. An application with reliable local history could reconstruct the pending summaries in memory at the lowest cost. Compare the verified options when the receiver has to check another worker's decisions. At 32 decisions with growing evidence, sending checked deltas separately took 36,623 evidence bytes against 29,470 for a single delta. A shared cache closed that gap entirely when evidence stayed fixed. The [atomic update](catchup.md) still protects against committing half of an unverified sequence.

## When could a team handle missing saves with its own policy?

A [custom Rego application](../experiments/journal_gaps/checkout.rego) considered every legal grouping of up to four records with unknown save boundaries under one checkout policy. It matched PremiseWire on [1,796 comparisons](../experiments/journal_gaps/RESULTS.md#comparison-with-open-policy-agent). The reason to test PremiseWire is whether a reusable comparison that Python and Node.js can verify independently costs less to maintain across changing policies. The study did not measure that cost.

## If the only question concerns one build attempt

A [short local script](../experiments/build_review/direct.py) handles ordered, trusted inputs well. It established three verdict matches that our general bounded analysis had left uncertain. Both implementations of [build review](build-review.md) now apply a separate single-attempt calculation. They [matched the script](../experiments/build_review/RESULTS.md) on 273 synthetic pairs. From previously saved files, the script took one command. The checked workflow took one command with an existing context or two to also establish the context. An independent recipient can use another command to check the packet against its own records. The benefit to measure is how much work a team saves by reusing those checks when services exchange reports.

## Is a smarter archive question enough?

In the [build explanation study](../experiments/build_explanation/RESULTS.md), the chosen question matched the coverage of a simple rule that favors job pairs with a known order on the other side. A single team could implement that rule. To establish value across teams, compare the work of keeping two services aligned on the original inputs, handling a missing archive record and checking that a late answer still belongs to the same request.

The [archive answer replay](../experiments/build_answer/RESULTS.md) found that the same local records settled the same questions in a direct script and a checked handoff. Keep the script for a single trusted service. For two services, measure whether checking the answer against a second authorized copy catches enough stale or substituted records to justify maintaining both integrations.

The [refresh study](../experiments/build_refresh/RESULTS.md) found a simpler local script with two authority reads matched the checked handoff on 360 schedules. The second read mattered in the simulated withdrawals. Where independent services already maintain this discipline, measure the extra work of keeping their historical claims and current permissions aligned before adopting another protocol.

## What would justify a paid pilot

Use an authorized read-only replay of one team's existing workflow. Include reruns that recovered before anyone looked, canceled permissions and reports drafted by a second service. Compare the current process, a direct lookup and the verified handoff. Track wrong releases, correct reports withheld, private fields retained, reviewer minutes and maintenance effort. Stop pursuing this workflow if a short local check meets the same requirements for less effort. The [pilot plan](pilot.md) defines proposed thresholds. The project has no measured willingness to pay from this exercise.
