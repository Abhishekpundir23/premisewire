# Did the evidence change while a reply was in flight?

A QA assistant recommends refreshing a release note after build 29 fails. A separate device check still supports QA's conclusion. By the time the reply arrives, build 30 has passed. QA's conclusion is still positive and the recommendation is still `refresh`. **The old citation refers to a different build.**

Use [follow-up checks](followup.md) to decide what a reviewer should do now. Use a reply when another process may deliver that decision later. The receiver checks the target, the request, the evidence the sender should have reviewed and the evidence available on delivery.

## Run the example

From a checkout with PremiseWire installed, open a local interactive replay. It shows the two replies arriving in reverse order, a note unrelated to the decision, a missing writer and its return.

```sh
python3 examples/late_replies.py > late-replies.html
```

The same example can travel through a queue as compact JSON. The host assigns `qa-29` and keeps its own record of which target and histories belong to that request. This example uses [three bundled network documents](../examples/network).

```sh
before=examples/network/before.pwn
reviewed=examples/network/after.pwn
latest=examples/network/latest.pwn
premisewire reply "$before" "$reviewed" qa --request qa-29 > reply.json
premisewire verify-reply reply.json qa --request qa-29 \
  --before "$before" --reviewed "$reviewed" --latest "$latest"
```

The second command deliberately exits 1. The JSON says `"state":"stale"`, `"same_action":true` and `"origins":["build"]`. Compare the two receipt hashes. Try `--latest "$reviewed"` to see the same reply when no newer information has arrived. Add `--unavailable build` at delivery to see a blocked decision.

### Read the result

| State | Exit | What the receiving application should do |
| --- | ---: | --- |
| `current` | 0 | The exact decision receipt still matches this delivery checkpoint. The reply can be presented for review. |
| `stale` | 1 | Set aside the old citation. Show the latest evidence and obtain a new reply if needed, even when the step is unchanged. |
| `blocked` | 1 | Hold the reply and ask the sources in `missing` for up-to-date records. No latest verdict or receipt is available. |
| Invalid input | 2 | No result on stdout. Check stderr for a malformed reply, wrong request, mismatched pin, incompatible policy or broken writer history. |

Check `current` or `state` first. `same_action` is a comparison of two suggested review steps. `same_snapshot` compares the entire network, including unrelated records. Both can mislead in isolation.

- `issued_action` and `required_action` answer the same question against the **original baseline**. For example, both may ask to refresh the original citation.
- `reviewed_status` and `latest_status` are the verdicts at review and delivery. `reviewed_receipt` and `latest_receipt` also track the active evidence, even on alternative paths.
- `origins` names the affected sources **since the review**, including missing writers, once each even if several paths reach the target. `missing` is the unavailable subset.
- `before_snapshot`, `reviewed_snapshot` and `latest_snapshot` identify full network captures. Their values include each capture's availability list.

The first network must have all sources available and support the selected recommendation. The review may conclude `supported`, `refuted`, `unknown` or `conflict`. An unavailable target or ancestor at review prevents issuance. Ask for the missing evidence with [followup](followup.md) instead. An unrelated unavailable writer is allowed. Repeat `--unavailable NAME` when issuing and `--reviewed-unavailable NAME` when verifying to reproduce that review. At delivery, `--unavailable NAME` refers to the newest records only. A single file argument may be `-` for stdin.

## Python

```python
from pathlib import Path
from premisewire import canonical, issue_reply, verify_reply

base, at_review, now = (
    Path(f"examples/network/{name}.pwn").read_text(encoding="utf-8")
    for name in ("before", "after", "latest")
)
packet = issue_reply(base, at_review, "qa", request="qa-29")
wire = canonical(packet).encode("utf-8")
result = verify_reply(
    wire, "qa", request="qa-29", before=base, reviewed=at_review, latest=now
)
assert result["same_action"] and not result["current"]
assert result["state"] == "stale"
```

Use `expected_latest=pin` or `--expect-latest PIN` when an independent authority supplies a current network fingerprint. The receiver then refuses to use a different delivery snapshot, even if the cached one was internally consistent. A pin read from the incoming reply or computed from the same potentially outdated file cannot establish freshness. Without an independent update, the receiver cannot see an unannounced change.

## Transfer and verification

1. Assign a distinct request ID matching `[a-z][a-z0-9_-]{0,47}`. Retain the request ID, expected node, original baseline, reviewed histories and availability in the receiving system. Do not let an incoming message choose its own verification context.
2. The sender returns a `premisewire/reply/1` object. Its exact fields are `format`, `request`, `node`, `before_snapshot`, `reviewed_snapshot`, `before_receipt`, `reviewed_receipt`, `status` and `action`. The last two fields describe the reviewed target. Each field is a string. No free-text evidence travels in the object.
3. Transfer [canonical JSON](protocol.md) as UTF-8 with at most one trailing LF. Additional whitespace, duplicate keys, a BOM and reordered fields are rejected on the wire. Python also accepts an already validated dictionary. Pass the original bytes when checking a received message.
4. The receiver reconstructs the reply from trusted records and compares every field. Each writer's reviewed log must extend its baseline, and its latest log must extend its reviewed log. Merely extending the same baseline twice would allow divergent histories.
5. The receiver compares the [decision receipts](network.md#receipt-format) at review and delivery. A receipt includes the target, its policy, active relevant observations and upstream receipts. A new event ID with identical wording counts as new evidence. A temporary dispute followed by withdrawal can restore the original receipt. The check describes the two endpoints. To investigate what happened in between, compare intermediate histories.

The [Node.js client](../integrations/node/README.md#verify-a-delayed-reply) accepts two verified traces with the same baseline and three independently trusted capture fingerprints. Its host must establish ordered writer histories. The [MCP trace server](mcp.md#return-a-reply-for-later-delivery) can expose a host-selected reply to an agent without letting it select the request or source files.

The `verify_reply` function is a read-only check. Use the [local inbox](inbox.md) when several workers need to record one result across retries or restarts. The host authenticates senders, chooses authoritative snapshots, tracks pending requests and handles duplicate deliveries. A matching digest cannot establish identity or prove someone read the evidence. A successful check grants no approval and consumes no request. If the underlying state can change before recording a decision, compare the checkpoint again inside the host's write transaction.

[Inspect the comparison against action-only, whole-snapshot and dependency-aware checks](late-results.md).
