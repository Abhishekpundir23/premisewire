# Check an agent’s proposed response to a correction

A build result is withdrawn and replaced by a failure. QA still has a separate device pass. An assistant suggests keeping QA’s earlier recommendation exactly as it was. The verdict remains supported, but the evidence behind it has changed. The correct review step is to **refresh** QA’s receipt.

`followup` checks one previously supported recommendation against a [network trace](network.md). The recipient supplies trusted copies of the earlier and later network histories and identifies unavailable agents independently. PremiseWire replays both versions, checks the complete trace and returns a review step. The command is read-only. It never withdraws an observation, writes a receipt, contacts a source or grants release authority.

## Try the bundled example

From the checkout with PremiseWire installed, save a trace and check the step for QA.

```sh
before=examples/network/before.pwn
after=examples/network/after.pwn
premisewire trace "$before" "$after" > trace.json
premisewire followup trace.json qa --before "$before" --after "$after" --proposed refresh
```

The result includes `action="refresh"`, `matches=true`, `receipt_current=false` and `origins=["build"]`. Change the proposal to `keep` and the command prints the same recommended step with `matches=false`, then exits 1. Omit `--proposed` to ask for the step directly.

Compare three readers of this trace.

| Node | Step | Why |
| --- | --- | --- |
| `docs` | `keep` | The editor’s note affects no input needed for this decision. |
| `qa` | `refresh` | A device check independently supports the same conclusion. The build citation changed. |
| `coordinator` | `withdraw` | The failure refutes packaging readiness and the dependent recommendation. |

If QA is unreachable, mark it unavailable in both commands. The coordinator now needs a fresh report from QA.

```sh
premisewire trace "$before" "$after" --unavailable qa |
  premisewire followup - coordinator --before "$before" --after "$after" \
    --unavailable qa --proposed request
```

Repeat `--unavailable` for additional sources. At most one file can be `-` for stdin. A missing report and a report that establishes no verdict call for different steps.

If a response may wait in a queue, [bind it to this review and check it again at delivery](reply.md). A match on the suggested step alone can hide a superseded citation.

## Review policy

The earlier verdict must be `supported`. Use [trace](network.md#decide-what-to-review) to inspect other transitions.

| Latest evidence for this node | Action | Suggested review step |
| --- | --- | --- |
| Supported with the same receipt | `keep` | Retain the earlier recommendation and its receipt. |
| Supported with different evidence | `refresh` | Recheck the citations and obtain a new receipt. |
| Refuted | `withdraw` | Withdraw the earlier positive recommendation from consideration. |
| Unknown or conflict | `pause` | Suspend reliance on the recommendation while the uncertainty or disagreement is resolved. |
| This node or any ancestor is unavailable | `request` | Ask the missing sources for fresh records before reassessing. |

The result names the node, both network fingerprints (`before_snapshot`, `after_snapshot`), the earlier and later verdicts, whether the receipt is current, the affected origins and the missing sources. For `request`, `after` is null. `origins` covers every affected source on a relevant path. For a minimum explanation of a changed verdict, use [why-network](network.md#explanations).

An explicit `abstain` proposal always disagrees with the prescribed step. Omitting a proposal leaves both `proposed` and `matches` null. The CLI exits 0 when the proposal matches or none was provided, 1 on disagreement, and 2 on invalid inputs or failed verification. A disagreement still returns the checked action. An error yields no action.

## Local agent tools

An agent connected to [the read-only trace server](mcp.md#trace-a-correction-across-agents) can call `check_followup` with `{"node":"qa","proposed":"keep"}`. The server computes the response from the two histories its host selected at startup. The proposal is optional. Read the returned `action` directly in the client and handle any mismatch before showing the recommendation.

## Python

Pass both trusted sources as strings and the received trace as a dictionary. For JSON received as bytes, `decode` rejects malformed input and duplicate fields.

```python
from pathlib import Path
from premisewire import check_followup
from premisewire.protocol import decode

result = check_followup(
    decode(Path("trace.json").read_bytes()),
    "qa",
    before=Path("examples/network/before.pwn").read_text(encoding="utf-8"),
    after=Path("examples/network/after.pwn").read_text(encoding="utf-8"),
    proposed="keep",
)
assert result["action"] == "refresh" and result["matches"] is False
```

Supply `unavailable=["qa"]` when verifying the example with the missing report. An invalid proposal, unsupported baseline, unknown node or inconsistent trace raises `WireError`. The host still has to authenticate writers, choose the right histories and check their freshness. Verification cannot detect a later observation that was never received.

## Node.js

A Node.js 22+ receiver can check a proposed step without receiving the evidence text. For this local example, generate the two fingerprints from the trusted bundled sources and use the same ordered pair to make the trace.

```sh
before=examples/network/before.pwn
after=examples/network/after.pwn
premisewire network "$before" > trusted-before.json
premisewire network "$after" > trusted-after.json
premisewire trace "$before" "$after" > trace.json
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
import { checkFollowup } from './integrations/node/check-followup.mjs';
const pin = path => JSON.parse(readFileSync(path, 'utf8')).fingerprint;
const result = checkFollowup(
  readFileSync('trace.json'), pin('trusted-before.json'), pin('trusted-after.json'),
  'qa', 'keep'
);
console.log(result.action, result.matches); // refresh false
JS
```

Pass the original compact JSON as UTF-8 bytes or text with at most one final LF. Omit the last argument for guidance alone. An invalid trace, node, proposal or earlier verdict throws. The result has the same fields as Python.

In an integration, obtain both fingerprints independently of the incoming trace from a trusted process that validated the ordered histories and latest availability. The [Node verifier](../integrations/node/README.md#verify-a-correction-across-agents) checks the receipt chain, routes and review lists. Only a receiver with the original sources can replay local rules and check that every earlier writer history was preserved. A matching proposal grants no permission to act.
