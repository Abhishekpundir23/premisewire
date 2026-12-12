# Trace a correction across agents

A build assistant used a result from the wrong branch. It withdraws the pass and reports a failure. Two readers cite that build. QA also has an independent lab result. Packaging requires a valid build. A coordinator relies on both readers.

Does the coordinator have two separate reasons to change its answer? Which receipts should the other agents keep?

## Run the example

Use the [earlier](../examples/network/before.pwn) and [later](../examples/network/after.pwn) histories from the checkout with PremiseWire installed. All commands run offline.

```sh
before=examples/network/before.pwn
after=examples/network/after.pwn
premisewire trace "$before" "$after" --format html > trace.html
premisewire trace "$before" "$after" > trace.json
premisewire why-network "$before" "$after" coordinator
```

Open `trace.html` in a browser. The arrows follow the correction to readers whose receipts need attention.

![One build correction reaches QA and release, then meets again at the coordinator](network.png)

The build, release and coordinator verdicts changed. QA can still support its answer using the device check, but needs a fresh receipt. A separate documentation edit affected no input used by the guide or support decision. Both of their receipts remain current.

`why-network` identifies one original change, `[["build:checks.pass"]]`. A hypothetical substitution switches the build for **both readers at once**. Counting the two paths as independent observations would double-count the correction.

## Write a network

A `.pwn` file links ordinary PremiseWire documents. A node names one agent decision and the goal it exports. The following complete network is ready to save as `delivery.pwn`.

```text
network 1 parcel.42

node build checks.pass
wire 1 ci.42
source ci checks.pass
ci:1 + checks.pass "Run 28 passed"

node delivery ready
use build as verified
wire 1 delivery.42
source desk packed
rule go ready <- verified & packed
rule hold !ready <- !verified
desk:1 + packed "Box sealed"
```

Run `premisewire network delivery.pwn`. Both decisions are supported. Save another version with these two events immediately after `ci:1` inside the build block.

```text
ci:2 - ci:1 "Run 28 was for another branch"
ci:3 + !checks.pass "Run 29 failed"
```

The correction changes the delivery verdict to refuted without adding a delivery event. The receiving policy uses `verified` exactly as an input. Only the build decision supplies it. All four [truth states](semantics.md) cross a link intact. A conflict satisfies neither a positive nor a negative rule premise. A goal that simply exports an alias preserves the original conflict.

### Rules for composing documents

- Start with `network 1 <name>`. Write each `node <id> <goal>` followed by zero or more `use <upstream-id> as <input>` lines and one complete `wire 1` document. Blank lines and whole-line `#` comments are allowed. Node order is immaterial.
- Each node has a distinct ID and a distinct wire session. Node IDs follow writer naming rules. Network names, goals and input aliases follow [atom naming rules](protocol.md). A goal is an unsigned, declared input or derived atom. It can be an alias.
- Each link needs a distinct upstream node and alias within that consumer. All links must lead to its goal, including alternative rule paths. Missing nodes, cycles, repeated aliases and local writers for a linked input are errors. Two consumers can read the same upstream decision.
- The compiler reserves the writer name `links`. Linked nodes use one of the 32 writer slots for aliases. A node may have no local writer if it has an upstream input. The ordinary [document limits](protocol.md) still apply per node. A network admits 1–32 nodes and at most 128 links, with an 8 MiB input limit.
- Only compare versions of the same network. Its name, goals, policies and links must match. Every earlier writer history must be a prefix of the later history. Append withdrawals and replacement observations to correct mistakes. Reordering independent writers, rules or nodes has no effect. Replacing an earlier event, deleting a writer’s history or reversing a correction is an error.

A shared origin means the same named node appears through multiple paths. The interpreter cannot infer that two separately recorded observations in unrelated sessions describe the same real-world event. Represent shared evidence once and link to it.

## Decide what to review

`trace` compares two endpoints, treating the first as an available baseline. It groups earlier decisions by the action needed.

| State | Meaning | Suggested action |
| --- | --- | --- |
| `changed` | The verdict differs. | Reconsider the earlier recommendation and inspect the explanation. |
| `renew` | Same verdict, different active local evidence or upstream receipt. | Review the new citation before relying on it. |
| `blocked` | A selected source or an ancestor is unavailable. No current verdict or receipt is issued. | Request fresh evidence. |
| `current` | All evidence covered by the receipt matches. | Keep the receipt if the snapshot itself is sufficiently recent. |

`review` includes the first three groups once per node. A row’s `via` lists affected immediate parents. `origins` identifies distinct nodes with relevant local changes or missing observations anywhere upstream, including the node itself. `missing` lists the unavailable subset. `local_changed` is null when the node itself was marked unavailable.

For an earlier supported recommendation, the HTML table shows the suggested [review step](followup.md). It distinguishes a changed verdict that calls for withdrawal from one that needs a pause. The CLI, Python, Node.js and MCP can check a proposed step against that policy. Other baselines keep the general receipt state.

A receipt follows all active observations on every path to the goal, including alternatives that did not fire. An unrelated event can change the history fingerprint without affecting a receipt. Adding and then withdrawing an assertion can restore an earlier receipt. Compare intermediate versions separately to investigate what another agent could have acted on between those moments.

### Unavailable and unknown

If QA fails to deliver its update, retain the last observed block and declare the gap explicitly.

```sh
premisewire trace "$before" "$after" --unavailable qa --format html > waiting.html
```

Both QA and the coordinator are blocked. A blocked decision has `status=null` and `receipt=null` in the later capture. Other branches remain usable. This deliberately conservative rule also blocks a reader with independent evidence. An available agent reporting `unknown` has instead supplied a valid snapshot, so alternative evidence may still establish a downstream answer.

Repeat `--unavailable` for several nodes. The host establishes availability and freshness. Silence alone cannot reveal that a new report exists. When a writer returns, compare from the earlier complete baseline to the newly available histories.

### Explanations

`why-network BEFORE AFTER NODE` works back to original inputs of the named decision. Its `changed` array contains relevant inputs with different active signs, named `node:atom`. The trace’s `changed` array instead lists decisions with different verdicts. Receipt replacements alone never count as input state changes.

The engine checks which smallest groups of later input states suffice to give the new verdict when substituted into the earlier states. It evaluates all combinations through 16 relevant input changes, counts all ties in `total` and shows up to eight in `sets`. Above the limit, a changed verdict returns all relevant changes as one sufficient group with `minimum=false`, `truncated=true` and `total=null`. An unchanged verdict has no groups. The command refuses a target with missing dependencies. These substitutions are hypothetical and produce no stored observations.

### Exit codes

A valid comparison exits 0. Add `--fail-on-review` to print the same report and exit 1 when any earlier decision needs review. Invalid sources, incompatible histories and failed verification exit 2. A successful comparison or verification does not authorize a release.

## Verify a handoff

A recipient with trusted copies of both versions can reproduce the comparison field for field. Also supply the same independently known availability flags if there were missing agents.

```sh
premisewire verify-trace trace.json --before "$before" --after "$after"
```

In Python, use `capture_network(source)`, `trace_network(before, after)`, `explain_network(before, after, target)` and `verify_trace(report, before=before, after=after)` from `premisewire`. Pass the contents of each source file as a string. All four accept `unavailable=()` for the latest version. Invalid input raises `WireError`.

The [Node.js reader](../integrations/node/README.md#verify-a-correction-across-agents) can check the receipt chain, paths and review list without event text. It requires two trusted fingerprints in order, obtained independently from a process that checked both histories. It cannot replay the original rules or establish the prefix relationship using hashes alone. [MCP clients](mcp.md#trace-a-correction-across-agents) can ask for a bounded read-only explanation without receiving either source document.

### Receipt format

All hashes below are SHA-256 of compact [canonical JSON](protocol.md). The capture format is `premisewire/network/1` and the trace format is `premisewire/trace/1`.

For the policy ID and history digest of a linked node, add one implicit declaration, `source links <aliases>`, just after its wire header. Include all aliases in sorted order. There are no events under this writer. The upstream bindings enter the decision receipt through `refs`. An unlinked node keeps its ordinary policy unchanged.

1. Each node’s `snapshot` commits to its complete local log. `local` hashes the ordinary [receipt](../src/premisewire/receipt.py) facts mapping for active, goal-relevant observations. An unavailable node retains its last log digest and reports `local=null`.
2. For each available decision, build a mapping `refs` from each alias to `[parent_id, parent_receipt]`. The node’s receipt hashes the following array.

```text
["premisewire/decision/1", network_name, node_id, policy_id, goal, local, status, refs]
```

3. The network fingerprint hashes the capture omitting only its own `fingerprint` field. A trace embeds both captures and the derived comparison. HTML is a human-readable view. Verify the JSON before sharing a decision with another system.

Treat the source files as private. Reports omit event text and full rules, but still reveal identifiers, dependency relationships, verdicts and hashes. Hashes do not authenticate senders or conceal low-entropy facts.

## Connect a checks document

For progress within one GitHub Actions attempt, put the [single-run importer’s](pilot.md) `checks.pw` under a node header. In a private folder with the exported file, run the following commands.

```sh
{
  printf 'network 1 delivery.42\nnode build checks.pass\n'
  cat checks.pw
  printf '\nnode packaging ready\nuse build as verified\nwire 1 packaging.42\n'
  printf 'rule go ready <- verified\nrule wait !ready <- !verified\n'
} > checks.pwn
premisewire network checks.pwn
```

Save the earlier and later network versions separately. The importer records decisive job outcomes only. Use [attempt-specific comparisons](reruns.md) for job progress and separate reruns. A new attempt has a different policy and cannot extend the earlier network history.

[See the five-agent study, including the simple queue that matched every review list](network-results.md).
