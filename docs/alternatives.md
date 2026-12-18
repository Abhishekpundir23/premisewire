# Where PremiseWire might earn a place

A release owner already has a CI dashboard. The useful question is whether one assistant can pass a correction to another after a pause, preserve which evidence the reviewer saw, and keep the actual answers out of draft state. The first buyer to test is a team that already runs several assistants against the same build. The practical alternative is a small check added to its current workflow.

## What teams can already use

| Existing option | What it already covers | What we would have to demonstrate |
| --- | --- | --- |
| [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) | Required status checks and dismissal of stale approvals after changes to a diff | Show a missed failure and a later recovery in a reviewer's own interval. A [workflow rerun](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs) can reuse the same commit. |
| [CodeRabbit Explain](https://docs.coderabbit.ai/explain) | A structured review of a pull request and a merge control that refuses stale review artifacts | Demonstrate value across separate workers and reviewer histories beyond a single review surface. CodeRabbit already has the workflow integration a reviewer expects. |
| [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) | Checkpoints, interrupted workflows and recovery of application state | Show that an independent receiving service can verify a draft more cheaply than maintaining the team's own check. LangGraph can host either approach. |
| [Zep facts](https://help.getzep.com/v4/facts) | Timestamped relationships and inferred validity intervals | Demonstrate a need for replay of specific job records and permission checks, alongside memory. |
| [Skyflow tokenization](https://docs.skyflow.com/docs/tokenization) | Replacing sensitive data with tokens | Demonstrate the extra value of tying a historical field to an exact current ticket queue. Keeping values out of the model is already an established approach. |
| [Amazon Bedrock Automated Reasoning](https://docs.aws.amazon.com/bedrock/latest/userguide/automated-reasoning-checks-concepts.html) | Formal checks against a policy built from rules and variables | Demonstrate value in the changing evidence and delivery history of a review. Checking a claim against rules is established. |

[Agent2Agent](https://a2a-protocol.org/latest/specification/) covers exchanges of messages, tasks and artifacts. [MCP tools](https://modelcontextprotocol.io/specification/latest/server/tools) let clients call capabilities supplied by a server. PremiseWire has a local [MCP review tool](review-tool.md). A2A interoperability has yet to be tested. A team can keep its existing transport. The current trial concerns the meaning and freshness of one item in a report.

## Evidence and counterexamples

The [LangGraph rehearsal](../integrations/langgraph/README.md) tested four application designs inside the same running framework. Across 19 cases, rechecking literal values and resolving references both prevented wrong reports. Only the latter rejected the prior queue when visible answers stayed the same. The literal drafts carried 34 explicit cells in checkpointed state, the references zero. The template delivered every available report without carrying a draft. A team with a fixed dashboard should try the template first.

The [queue experiment](../experiments/cause_queue/RESULTS.md) found that a local calculation from trusted jobs was faster than verifying an incoming queue. An earlier [SQLite comparison](../experiments/tracked/RESULTS.md) tied the tracked store on invalid writes. These results rule out a blanket claim of better speed or correctness than a conventional application. The other products above were assessed from their documentation. We have no comparative measurements of their failure rates, latency or price.

A [versioned SQLite handle table](../experiments/restart/RESULTS.md) matched the reference reader on all 19 cases after process restart. Both used the same fresh review authority. The lookup wrote 767 bytes of drafts against 1,487 for references, excluding its registry. A [durable LangGraph replay](../integrations/langgraph/README.md) counted 36 stored answer occurrences for the five unavailable reports after checked copies withheld delivery. The equivalent reference drafts left no explicit answers. For a team that already shares a mapping table, shorter handles may be preferable.

## What would justify a paid pilot

Use an authorized read-only replay of one team's existing workflow. Include reruns that recovered before anyone looked, canceled permissions and reports drafted by a second service. Compare the current process, a direct lookup and the verified handoff. Track wrong releases, correct reports withheld, private fields retained, reviewer minutes and maintenance effort. Stop pursuing this workflow if a short local check meets the same requirements for less effort. The [pilot plan](pilot.md) defines proposed thresholds. The project has no measured willingness to pay from this exercise.
