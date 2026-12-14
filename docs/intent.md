# Turn three judgments into a proposed read

A reviewer writes “I already know the old receipt is stale. What’s the result of the new checks?” A routing agent needs to distinguish a mention of a receipt from a request to verify it. The caller wants only the current verdict.

The `propose` command and the Python and Node.js adapters accept three judgments supplied by your application. They do not invoke a model or interpret the text. Each judgment must be exactly `yes`, `no` or `unsure`.

| Judgment | Question |
| --- | --- |
| `status` | Does the caller ask for the current verdict? |
| `receipt` | Does the caller ask whether the earlier receipt is current? |
| `clarify` | Is the request ambiguous or outside the available operations? |

Three of the 27 combinations propose an action. Every other valid combination asks for clarification.

| Status | Receipt | Clarify | Selection |
| --- | --- | --- | --- |
| yes | no | no | `status` |
| no | yes | no | `receipt` |
| yes | yes | no | `both` |
| All other valid combinations | | | `clarify` |

An unsure judgment anywhere prevents an action. Missing judgments, extra members and malformed values are errors. All three judgments concern **what was requested**. For example, a judgment of `yes` on `receipt` asks for a check. The answer to that check can still be false.

## Run a local round trip

Install the package from the checkout and run from the repository root. Here the host independently chose `status` and allows either field. The example replays recorded fingerprints, so it cannot establish live freshness.

```sh
before=examples/rerun/before.json
after=examples/rerun/after.json
pin=$(python3 -c 'import json,sys;print(json.load(sys.stdin)["fingerprint"])' < "$before")
headpin=$(python3 -c 'import json,sys;print(json.load(sys.stdin)["fingerprint"])' < "$after")
premisewire scope propose --case parcel --baseline "$pin" \
  --status yes --receipt no --clarify no |
premisewire scope confirm status - "$before" "$after" \
  --case parcel --baseline "$pin" --grant both --latest "$headpin"
```

The only field returned is `{"status":"unknown"}`. Change `--receipt no` to `--receipt yes` while keeping the confirmed choice fixed. The host rejects the broader request with exit code 2 before opening either capture. For a valid proposal, `propose` exits 0 even if the selection is `clarify`. The separate `confirm` command exits 1 for clarification, denial or an unavailable or superseded result.

## Python

```python
import json
from pathlib import Path
from premisewire.intent import propose_scope
from premisewire.scope_confirm import resolve_confirmed_scope

def snapshot(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())

baseline = snapshot("before")["fingerprint"]
request = propose_scope(
    "parcel", baseline, {"status": "yes", "receipt": "no", "clarify": "no"}
)
response = resolve_confirmed_scope(
    request, case_id="parcel", baseline=baseline,
    confirmed="status", grant="both",
    load=lambda: (snapshot("before"), snapshot("after")),
    latest=lambda: snapshot("after")["fingerprint"],
)
assert response["answer"] == {"status": "unknown"}
```

The [Node.js adapter](../integrations/node/README.md#combine-three-judgments) emits the same `premisewire/scope/1` message. Only the selection crosses the wire alongside the case, baseline and format. Existing hosts need no new decoder.

## Keep the caller in control

1. Ask the caller which fields they want before revealing the proposal. Bind that choice to their authenticated session, case and original observation. Never copy the model selection into `confirmed`.
2. Require an exact match, including when a mismatch would request fewer fields. If the two choices disagree, pause to resolve it. Allow a deliberate fresh request with the caller's selection. Never retry the rejected proposal through an unconfirmed endpoint.
3. Enforce host permissions, validate both observations and read the current fingerprint after reconstruction. Follow the [host contract](scope.md). A match cannot expand what the caller may see or authorize deployment.
4. If the caller asks about citation currency, require an explicit `receipt_current` result. A passing verdict by itself does not establish that an earlier receipt remains current.

The [paired experiment](../experiments/intent/RESULTS.md) compares a four-choice menu with three binary questions. Its fallback reader can make the same mistake as a model. Do not substitute an automated second opinion for the caller's choice.
