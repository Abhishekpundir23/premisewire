# Ask for specific release evidence

A reviewer wants to know whether the checks still pass. An assistant proposes fetching that verdict **and** checking whether the earlier receipt is current. Even a host allowed to return both should respect what the reviewer chose.

Use `scope confirm` for a proposed read. Take the confirmed choice from an independent control in the caller's session. Show the case and the original observation alongside it. Do not prefill confirmation from the assistant's message. A mismatch rejects the proposal before accessing either capture. The host checks its own permission separately.

| Choice | What the caller wants | Fields on success |
| --- | --- | --- |
| `status` | How do the required jobs stand now? | `status` |
| `receipt` | Does the original receipt still describe the current evidence? | `receipt_current` |
| `both` | Answer both questions | `status` and `receipt_current` |
| `clarify` | Ask the caller to specify a question | None |

A `supported` verdict alone tells you nothing about receipt currency. Require an explicit `receipt_current` value of `true` before reusing the citation. Neither answer authorizes a release.

## Try the CLI

Run this from the checkout with the package installed. The fixture stands in for a trusted capture store. The last observation here is simulated by a file prepared ahead of time.

```sh
work=$(mktemp -d)
before=examples/rerun/before.json
after=examples/rerun/after.json
fingerprint() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)["fingerprint"])' < "$1"
}
pin=$(fingerprint "$before")
fingerprint "$after" > "$work/head"
premisewire scope request status --case parcel --baseline "$pin" > "$work/request.json"
premisewire scope confirm status "$work/request.json" "$before" "$after" \
  --case parcel --baseline "$pin" --grant both --observe "$work/head"
```

The answer contains only `{"status":"unknown"}`. Change the confirmed choice after `confirm` to `both` and the same request fails. To ask both questions, create a new proposal and independently confirm it. The original receipt is stale in this fixture.

The request can come from stdin as `-`. Captures and the final observation must be files. `--observe` reads one current fingerprint or the word `unavailable` with an optional final LF. For recorded replays use `--latest FINGERPRINT` or `--unavailable` instead. Keep these inputs under host control.

- Exit 0 means a request was created or an answer returned.
- Exit 1 means the host produced an outcome without evidence. Check `outcome`.
- Exit 2 means invalid input or an error, including mismatched confirmation. Do not fall back to an unconfirmed read.

## Python host

```python
from pathlib import Path
import json

from premisewire.scope import scope_request
from premisewire.scope_confirm import resolve_confirmed_scope

def fixture(name):
    return json.loads(Path(f"examples/rerun/{name}.json").read_bytes())

pin = fixture("before")["fingerprint"]
proposal = scope_request("parcel", pin, "receipt")
response = resolve_confirmed_scope(
    proposal,
    confirmed="receipt",
    case_id="parcel",
    baseline=pin,
    grant="both",
    load=lambda: (fixture("before"), fixture("after")),
    latest=lambda: fixture("after")["fingerprint"],
)
assert response["outcome"] == "answered"
assert response["answer"] == {"receipt_current": False}
```

For Node.js see the [matching example](../integrations/node/README.md#confirm-the-selected-release-fields). The lower-level `resolve_scope`, `resolveScope` and `scope resolve REQUEST BEFORE AFTER` interfaces check the grant without confirmation. Use those only for direct choices already controlled by the caller or for experiments. The [selection study](../experiments/scope/RESULTS.md) explains the risk of routing inferred requests straight to these APIs.

## Wire and host contract

A `premisewire/scope/1` request consists of exactly `format`, `case`, `baseline` and `select`. Encode the object in canonical, compact, sorted UTF-8 JSON. At most one trailing LF is allowed. Limit the entire request to 1,024 bytes. Python also accepts an in-process dictionary. The case starts with a lowercase ASCII letter and can include lowercase letters, digits, underscores and hyphens, up to 48 characters. The baseline is the 64 lowercase hexadecimal digits of the first capture's fingerprint.

1. Authenticate the caller and bind case, baseline, permission and confirmation to the same session. Get the approved selection and host grant independently of the proposal. Match the exact selection even when the proposal requests fewer fields.
2. `clarify` returns without loading evidence. A grant of `none`, `status`, `receipt` or `both` must cover every requested field. Otherwise `denied` returns no evidence. A partial grant never yields a partial answer.
3. Supply synchronous readers. For an allowed read, `load` provides the original and later captures in order. The host rebuilds both and checks the baseline and their [relationship](reruns.md). Invalid evidence raises an error.
4. `latest` supplies the trusted current fingerprint after reconstruction. Missing availability (`None` in Python or `null` in JavaScript) yields `unavailable`. A different valid fingerprint yields `superseded`. Reread before relying on an old answer if the state can change again.
5. A `premisewire/scope-result/1` object has `format`, `case`, `request`, `outcome` and `answer`. Only `answered` carries an object. Other outcomes carry `null`. The verdict is `supported`, `refuted` or `unknown`. Receipt currency compares reconstructed receipts for equality.

The `request` value is SHA-256 over the canonical request without the optional LF. It correlates the reply with a request. It cannot authenticate the response, prevent replay or establish that a person confirmed anything. Use an authenticated channel and bind responses to the live session. These local interfaces supply no identity provider, network transport, authorization store or atomic guarantee after the final observation.
