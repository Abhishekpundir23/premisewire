# Why did my review change?

Mira saw the build fail at revision 2. Jo last reviewed the same note at revision 1, when the build passed. At revision 3 the build passes again. Asking about `brief` gives Mira the recovery at revision 3 and Jo the original failure at revision 2. Both answers describe the **first relevant event** since that person's last confirmed display or the note's opening.

The host starts a separate local Model Context Protocol (MCP) process for each reviewer. It exposes only `get_review_cause`. The assistant supplies a note ID. It cannot switch reviewers, choose files, grant itself a field, confirm a display or approve a release.

## Explore the offline replay

Run from the checkout with Python 3.11 or later.

```sh
PYTHONPATH=src python3 examples/review_tool_demo.py > review-tool.html
```

Open `review-tool.html`. Switch between Mira and Jo, select **Brief**, then select **Audit**. Choose **Revoke access to Brief** while looking at Audit. The entire queue is now stale. Expand **Inspect MCP messages** to see the request and response. This page replays synthetic calls recorded by the example. The host controls on the left simulate separate sessions.

## Try the live server

This shell example creates a private temporary directory, writes a synthetic three-note review and sends one request down a real stdio connection. It exits on end of input. The [Node.js example](../integrations/node/README.md#ask-why-one-review-changed-over-mcp) keeps the session open for multiple calls.

```sh
d="$(mktemp -d)"
PYTHONPATH=src python3 examples/review_tool_demo.py --write-case "$d"
PYTHONPATH=src python3 -m premisewire observer mcp "$d/feed.json" \
  --database "$d/desk.db" --case reviewtool --reviewer mira \
  --expected "$(cat "$d/expected.txt")" \
  --pending "$d/pending.json" --packets "$d/packets.json" <<'RPC'
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_review_cause","arguments":{"id":"brief"},"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
RPC
```

The successful reply contains this `structuredContent` and the same object encoded as text.

```json
{"id":"brief","attention":"new","cause":{"kind":"change","revision":3,"fields":{"status":["refuted","supported"]}}}
```

For a coding assistant, configure its trusted launcher with the absolute Python executable of an installed checkout. Use the same arguments after `python3`, replacing all shell substitutions with resolved strings. Reserve stdin and stdout for newline-delimited JSON-RPC. The [existing adapter](mcp.md) also accepts clients that initialize with `2025-11-25` or `2025-06-18`. Request `tools/list` to see the input and output schemas. The list omits all note IDs. Provide the permitted ID in the task itself, for example, “Use get_review_cause for brief and report the first change. Leave today's verdict undecided.”

## Read the answer

To compare a proposed report with a fresh check of the same tickets, use [the host report command](review-report.md). It keeps the first event separate from a live verdict.

| Value | How to use it |
| --- | --- |
| `new` | Describe the event in `cause`. The event can be earlier than the latest observation. |
| `open` | A previous issue still needs attention. The display interval contains no new event. |
| `clear` | The review rules found no reason to revisit this note. This says nothing about release readiness. |
| `isError: true` | Discard the answer. Ask the host to refresh. Never reuse an earlier response as a fallback. |

`open` and `clear` have a null cause. For `new` the following forms are possible.

- `change` gives the first revision and before/after pairs for changed, permitted fields only. `receipt_current` compares with the original receipt. A verdict can stay the same when the receipt expires.
- `lost` or `restored` gives the first revision of the gap or recovery. The intervening state is unknown.
- `access` reports a change to access or confirmation. `withheld` marks an unavailable comparison. Neither contains job values.

## What the host must do

1. Authenticate the reviewer. Choose safe, non-sensitive IDs, each beginning with a lowercase ASCII letter and containing at most 48 lowercase letters, digits, underscores or hyphens. **Every ID in the pinned set is queryable by that client.** If a task needs one ID, pin only that ID. Keep files, launch configuration and diagnostics outside the assistant's other tools and workspace.
2. Check the complete feed against a trusted publication digest, then [publish and prepare](review-desk.md) versioned notes with current grants. The demo's `expected.txt` is a convenience for synthetic data. In a real workflow obtain the digest independently of the packet sender.
3. Keep a private array of 1–256 `{reviewer,id,ticket}` records for this reviewer only. Supply the matching [canonical queue](cause-queue.md) in that order. At startup the server validates the queue and pins membership in memory. Changing the pending file cannot grant or revoke access to a running process.
4. **Publish withdrawals to the desk** with a higher note version and `grant` set to `none`. Publish later observations through the observer. On each valid lookup the tool checks every ticket and the publication in a read-only SQLite snapshot, reopens the packet array and required evidence, then checks the entire set in a second snapshot. A fully withheld queue skips the feed. There is no lock across file reads. A damaged neighboring packet, a withdrawn or confirmed ticket, or a new publication invalidates the answer. A temporarily unavailable file can be restored and checked again.
5. On a new publication or ticket set, stop the old server and start another with fresh inputs. Recheck access at delivery. The last snapshot cannot detect subsequent changes or recall an answer already sent. Only the host can confirm the exact rows actually displayed. A tool call never records a display.

Use trusted regular files in a host-controlled directory. The server bounds the feed at 8 MiB, the pending file at 1 MiB, the packet array at 256 KiB and request lines at 64 KiB. All inputs must be paths. Bad startup files stop the server. Unknown IDs, wrong tool arguments and failed lookups return the same generic tool error without a structured result. Malformed JSON-RPC gets a protocol error. This interface supplies no authentication, process isolation or protection against a host rolling back its own database.

Each answer rechecks the complete queue. A trusted host that needs every row can use `observer verify-causes` once. The [measurement](../experiments/review_tool/RESULTS.md) counts request and response bytes in an initialized session. The replay uses per-request metadata, so its frame sizes differ.
